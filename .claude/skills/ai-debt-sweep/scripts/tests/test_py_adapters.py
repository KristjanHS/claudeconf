"""Python adapters: basedpyright, deptry, grimp, astgrep-py + the project-env builder."""

import fcntl
import hashlib
import importlib
import shutil
import subprocess
import sys
import threading
from collections import Counter
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

census = importlib.import_module("census")

FIXTURE = HERE / "fixtures" / "pyfx"
REPO = Path("/r")
needs_uv = pytest.mark.skipif(not shutil.which("uv"), reason="uv not on PATH")


def diag(rule, line, msg, start=0, end=0):
    rng = {
        "start": {"line": line, "character": start},
        "end": {"line": line, "character": end},
    }
    return {"rule": rule, "file": "/r/m.py", "range": rng, "message": msg}


CLOCKS = ["time.time()", "dt.datetime.now()", "datetime.date.today()", "time.time_ns()"]


def test_basedpyright_keeps_only_import_symbols_and_clock_defaults(tmp_path):
    src = f"def f({', '.join(f'a{i}={c}' for i, c in enumerate(CLOCKS))}, d=dict()): ...\n"
    (tmp_path / "m.py").write_text(src)
    defaults = [
        diag("reportCallInDefaultInitializer", 0, "Function calls ...", i, i + len(c))
        for c in (*CLOCKS, "dict()")
        for i in [src.index(c)]
    ]
    diags = [
        diag("reportAttributeAccessIssue", 0, '"ghost" is unknown import symbol'),
        diag(
            "reportAttributeAccessIssue", 0, 'Cannot access attribute "x" for class "A"'
        ),
        *defaults,
        diag("reportUnusedVariable", 0, "unused"),
    ]
    stats: Counter = Counter()
    found = census.basedpyright_findings(
        tmp_path, [{**d, "file": str(tmp_path / "m.py")} for d in diags], stats
    )
    assert [(f["class"], f["symbol"]) for f in found] == [
        ("hallucinated-internal-symbol", "ghost"),
        *(("clock-tz-handling", c.split("(")[0]) for c in CLOCKS),
    ]
    assert stats == Counter(
        {"exempt:attribute-access": 1, "exempt:non-clock-default": 1, "unmapped": 1}
    )


def test_grimp_roots_prefer_importlinter_config_then_auto_detect(tmp_path):
    for d in ("pkg", "src/core", "tests", ".hidden"):
        (tmp_path / d).mkdir(parents=True)
        (tmp_path / d / "__init__.py").write_text("")
    assert census.grimp_roots(tmp_path) == [
        ("pkg", tmp_path),
        ("core", tmp_path / "src"),
    ]
    (tmp_path / "pyproject.toml").write_text(
        '[tool.importlinter]\nroot_packages = ["core"]\n'
    )
    assert census.grimp_roots(tmp_path) == [("core", tmp_path / "src")]
    for bad in ('root_packages = "core"', "root_package = 3", 'importlinter = "x"'):
        table = "[tool]" if bad.startswith("importlinter") else "[tool.importlinter]"
        (tmp_path / "pyproject.toml").write_text(f"{table}\n{bad}\n")
        assert census.grimp_roots(tmp_path) == [
            ("pkg", tmp_path),
            ("core", tmp_path / "src"),
        ], bad


def test_deptry_rows_land_on_the_dep_file_deptry_read():
    rows = [
        {"error": {"code": "DEP002", "message": "m"}, "module": "six", "location": {}},
        {
            "error": {"code": "DEP001", "message": "m"},
            "module": "yaml",
            "location": {"file": "/r/app/./a.py", "line": 4},
        },
    ]
    found = census.deptry_findings(REPO, rows, "requirements.txt", Counter())
    assert [(f["file"], f["line"]) for f in found] == [
        ("requirements.txt", None),
        ("app/a.py", 4),
    ]


def test_dedupe_drops_a_later_adapter_site_an_earlier_one_emitted(
    monkeypatch, tmp_path
):
    def emit(*sites):
        return lambda ctx: (
            [census.finding(c, "t", "a.py", ln, None, "m") for c, ln in sites],
            {},
        )

    monkeypatch.setitem(census.STACK_ADAPTERS, "py", ["first", "second"])
    monkeypatch.setattr(census, "NOT_BUILT", {})
    monkeypatch.setattr(census, "DEFERRED", {})
    monkeypatch.setitem(
        census.ADAPTERS,
        "first",
        emit(("swallowed-exception", 19), ("type-escape", None)),
    )
    monkeypatch.setitem(
        census.ADAPTERS,
        "second",
        emit(
            ("swallowed-exception", 19),
            ("swallowed-exception", 20),
            ("type-escape", None),
        ),
    )
    doc = census.census(tmp_path, "py")
    assert sorted((f["adapter"], f["line"] or 0) for f in doc["findings"]) == [
        ("first", 0),
        ("first", 19),
        ("second", 0),
        ("second", 20),
    ]
    assert doc["meta"]["deduped"] == 1


def test_py_env_honours_virtual_env_only_inside_the_target(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    inside, outside = repo / ".tox" / "py", tmp_path / "other" / ".venv"
    for v in (inside, outside):
        (v / "bin").mkdir(parents=True)
        (v / "bin" / "python").symlink_to(sys.executable)
    monkeypatch.setenv("VIRTUAL_ENV", str(outside))
    with pytest.raises(census.Skip, match="no project venv"):
        census.build_py_env(repo)
    monkeypatch.setenv("VIRTUAL_ENV", str(inside))
    assert census.build_py_env(repo)["source"] == f"venv {inside}"


@needs_uv
def test_py_env_builds_into_the_cache_never_the_target(tmp_path, monkeypatch):
    repo, cache = tmp_path / "repo", tmp_path / "cache"
    repo.mkdir()
    (repo / "pyproject.toml").write_text(
        '[project]\nname = "x"\nversion = "0"\ndependencies = []\n'
    )
    monkeypatch.setattr(census, "CACHE_ROOT", cache)
    monkeypatch.delenv("VIRTUAL_ENV", raising=False)
    env = census.build_py_env(repo)
    assert (
        env["python"].is_relative_to(cache)
        and (env["python"].parent.parent / ".ok").exists()
    )
    assert sorted(p.name for p in repo.iterdir()) == ["pyproject.toml"]
    subprocess.run(["uv", "venv", "-q", str(repo / ".venv")], check=True)
    assert census.build_py_env(repo)["source"] == f"venv {repo / '.venv'}"


@needs_uv
def test_py_env_never_installs_the_project_itself(tmp_path, monkeypatch):
    """`-e .` would run setup.py (egg-info into the repo); dynamic deps need the backend."""
    monkeypatch.setattr(census, "CACHE_ROOT", tmp_path / "cache")
    monkeypatch.delenv("VIRTUAL_ENV", raising=False)
    ed, dyn = tmp_path / "ed", tmp_path / "dyn"
    for d in (ed / "pkg", dyn / "pkg"):
        d.mkdir(parents=True)
        (d / "__init__.py").write_text("")
    (ed / "setup.py").write_text(
        'from setuptools import setup\nsetup(name="edx", version="0", packages=["pkg"])\n'
    )
    (ed / "requirements.txt").write_text("-e .\nsix  # deps only\n")
    (dyn / "pyproject.toml").write_text(
        '[build-system]\nrequires = ["setuptools"]\nbuild-backend = "setuptools.build_meta"\n'
        '[project]\nname = "dynx"\nversion = "0"\ndynamic = ["dependencies"]\n'
    )
    listing = {r: sorted(map(str, r.rglob("*"))) for r in (ed, dyn)}
    env = census.build_py_env(ed)
    assert env["source"].endswith("(1 local lines dropped)")
    site = Path(env["site"])
    assert [p.name.split("-")[0] for p in site.glob("*.dist-info")] == ["six"]
    with pytest.raises(census.Skip, match="dynamic"):
        census.build_py_env(dyn)
    assert {r: sorted(map(str, r.rglob("*"))) for r in (ed, dyn)} == listing


@needs_uv
def test_py_env_build_waits_on_a_concurrent_builder(tmp_path, monkeypatch):
    monkeypatch.setattr(census, "CACHE_ROOT", tmp_path / "cache")
    monkeypatch.delenv("VIRTUAL_ENV", raising=False)
    (tmp_path / "requirements.txt").write_text("# none\n")
    census.CACHE_ROOT.mkdir()
    env = census.CACHE_ROOT / f"pyenv-{hashlib.sha256(b'').hexdigest()[:12]}"
    with (census.CACHE_ROOT / f"{env.name}.lock").open("w") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        t = threading.Thread(target=census.build_py_env, args=(tmp_path,))
        t.start()
        t.join(0.5)  # an unlocked build takes ~0.06 s
        assert t.is_alive() and not env.exists()
    t.join(120)
    assert (env / ".ok").exists()


def test_py_env_memoizes_any_build_failure_as_skip(monkeypatch):
    calls = []

    def boom(repo):
        calls.append(repo)
        raise OSError("disk full")

    monkeypatch.setattr(census, "build_py_env", boom)
    ctx = {"repo": REPO}
    for _ in range(2):
        with pytest.raises(census.Skip, match="OSError: disk full"):
            census.py_env(ctx)
    assert len(calls) == 1


def test_py_env_skips_without_a_venv_or_dep_file(tmp_path, monkeypatch):
    monkeypatch.delenv("VIRTUAL_ENV", raising=False)
    (tmp_path / "pyproject.toml").write_text("[tool.ruff]\n")
    with pytest.raises(census.Skip, match="no project venv"):
        census.build_py_env(tmp_path)


LIVE = {
    "basedpyright": [
        ("clock-tz-handling", "app/a.py", "time.time"),
        ("dead-branches", "app/a.py", "<module>"),
        ("hallucinated-internal-symbol", "app/a.py", "not_there"),
        ("misplaced-defensiveness", "app/a.py", "<module>"),
    ],
    # dateutil is declared and installed: it resolves only through the project env's metadata;
    # fixtures/seed.py's import is out of census scope (LANG_SKIP)
    "deptry": [
        ("undeclared-import", "app/a.py", "yaml"),
        ("undeclared-import", "app/core/__init__.py", "requests"),
        ("unused-deps", "pyproject.toml", "six"),
    ],
    "grimp": [
        ("import-cycle", "app/b.py", "app.b->app.a"),
        ("layering-violation", "app/core/__init__.py", "requests"),
        ("protected-member-access", "app/a.py", "app.core._impl"),
    ],
    "astgrep-py": [
        ("dead-branches.const-flag", "app/a.py", "DEBUG"),
        ("inefficient-logic", "app/a.py", "<module>"),
        ("io-in-loop", "app/a.py", 'cur.execute("select * from t where id = %s", i)'),
        ("param-sprawl", "app/a.py", "go#1", 2),
        ("swallowed-exception", "app/a.py", "<module>"),
        ("type-escape", "app/a.py", "<module>", 2),  # `-> Any` + `cast`
        ("unbounded-fetch", "app/a.py", "<module>"),
    ],
}


@needs_uv
@pytest.mark.parametrize("name", sorted(LIVE))
def test_python_adapters_on_the_fixture(name, tmp_path, monkeypatch):
    """app/clean.py and tests/ hold the exempt twins (batched loop, logged except, non-clock default, constant flag)."""
    monkeypatch.delenv("VIRTUAL_ENV", raising=False)
    tools = census.CACHE_ROOT / f"tools-{census.lock_hash()}"
    if name == "astgrep-py" and not (tools / ".ok").exists():
        pytest.skip(f"tool cache not provisioned: {tools}")
    found, _ = census.ADAPTERS[name]({"repo": FIXTURE, "tmp": tmp_path, "tools": tools})
    assert (
        sorted(
            (
                f["class"],
                f["file"],
                f["symbol"],
                *([f["count"]] if "count" in f else []),
            )
            for f in found
        )
        == LIVE[name]
    )
