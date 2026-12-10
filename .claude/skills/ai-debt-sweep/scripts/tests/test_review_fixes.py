"""Review fixes: adapter-stamped delta, never-a-silent-0 health checks, scope filters, not-built rows."""

import ast
import importlib
import json
import os
import re
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

census = importlib.import_module("census")
REFS = HERE.parent.parent / "references"


def proc(stdout="", stderr="", rc=0):
    return subprocess.CompletedProcess([], rc, stdout, stderr)


def stub_census(monkeypatch, tmp_path, stack, adapters):
    monkeypatch.setattr(census, "provision", lambda: tmp_path)
    monkeypatch.setattr(census, "STACK_ADAPTERS", {stack: list(adapters)})
    monkeypatch.setattr(census, "ADAPTERS", adapters)
    return census.census(tmp_path, stack)


# ---------------------------------------------------------------- 1/2 delta


def test_census_stamps_each_finding_with_its_registry_adapter(monkeypatch, tmp_path):
    def stub(
        name,
    ):  # tool prefix deliberately != adapter name (py_test_smells vs pytestsmells)
        return lambda ctx: (
            [census.finding("weak-oracle", "other:x", f"{name}.py", 1, "t", "m")],
            {},
        )

    names = census.STACK_ADAPTERS["ts"]
    doc = stub_census(monkeypatch, tmp_path, "ts", {n: stub(n) for n in names})
    assert sorted(f["adapter"] for f in doc["findings"]) == sorted(names)
    assert all(f["file"] == f"{f['adapter']}.py" for f in doc["findings"])


def test_pytest_smell_row_added_between_censuses_reaches_the_delta(
    monkeypatch, tmp_path
):
    hit = {"id": "weak-oracle", "probe": "sole-weak-assert", "file": "tests/test_a.py"}
    hit |= {"line": 3, "test": "test_a"}
    runs = iter([[], [hit]])

    def smells(ctx):
        return census.pytest_smell_findings(tmp_path, next(runs)), {}

    old = stub_census(monkeypatch, tmp_path, "py", {"pytestsmells": smells})
    new = stub_census(monkeypatch, tmp_path, "py", {"pytestsmells": smells})
    d = census.delta(old, new)
    assert d["keys"] == {
        "weak-oracle::tests/test_a.py::test_a": {"old": 0, "new": 1, "d": 1}
    }


def test_class_delta_sums_count():
    def doc(n):
        f = census.finding("type-escape", "astgrep:t", "a.ts", None, None, "m", n)
        return {"meta": {"adapters": {"astgrep": {"status": "ok"}}}, "findings": [f]}

    d = census.delta(doc(5), doc(50))
    assert d["classes"]["type-escape"] == {"old": 5, "new": 50, "d": 45}


# ---------------------------------------------------------------- 3 never a silent 0

GITLEAKS_FTL = (
    "\x1b[90m12:37PM\x1b[0m \x1b[31mFTL\x1b[0m \x1b[1mFailed to load config\x1b[0m "
    '\x1b[36merror=\x1b[0m"failed to load extended config, err: open /nonexistent/x.toml"'
)


def test_gitleaks_config_error_is_skipped_not_clean(monkeypatch, tmp_path):
    monkeypatch.setattr(census.shutil, "which", lambda _: "gitleaks")
    monkeypatch.setattr(census, "run", lambda *a, **k: proc("", GITLEAKS_FTL, 1))
    with pytest.raises(census.Skip, match="no report: .*FTL Failed to load config"):
        census.adapter_gitleaks({"repo": tmp_path, "tmp": tmp_path})


TSC_TS5023 = "tsconfig.json(1,21): error TS5023: Unknown compiler option 'bogusOpt'."
TSC_TS18003 = "error TS18003: No inputs were found in config file '/r/tsconfig.json'."
TSC_UNUSED = "src/a.ts(2,7): error TS6133: 'x' is declared but its value is never read."


def run_tsc(monkeypatch, tmp_path, out, rc=2):
    (tmp_path / "tsconfig.json").write_text("{}")
    (tmp_path / "node_modules/.bin").mkdir(parents=True)
    (tmp_path / "node_modules/.bin/tsc").write_text("")

    def fake(cmd, *a, **k):
        if "--showConfig" in cmd:
            return proc('{"compilerOptions": {}}')
        return proc("Version 5.9.3") if "--version" in cmd else proc(out, "", rc)

    monkeypatch.setattr(census, "run", fake)
    return census.adapter_tsc({"repo": tmp_path, "tmp": tmp_path, "tools": tmp_path})


@pytest.mark.parametrize(
    ("out", "why"),
    [
        (TSC_TS5023, "config errors .*TS5023"),
        (TSC_TS18003, "config errors .*TS18003"),
        ("Segmentation fault", "no diagnostics parsed"),
    ],
)
def test_tsc_config_error_or_unparsed_exit_is_skipped(monkeypatch, tmp_path, out, why):
    with pytest.raises(census.Skip, match=why):
        run_tsc(monkeypatch, tmp_path, out)


def test_tsc_config_error_beside_findings_is_degraded(monkeypatch, tmp_path):
    found, stats = run_tsc(monkeypatch, tmp_path, f"{TSC_TS18003}\n{TSC_UNUSED}")
    assert len(found) == 1 and "TS18003" in stats["degraded"]


NOT_FOUND = (
    "Parsing error: {} was not found by the project service. Consider either including "
    "it in the tsconfig.json or including it in allowDefaultProject."
)


def run_eslint(monkeypatch, tmp_path, n_files, n_bad):
    repo = tmp_path / "repo"
    repo.mkdir(parents=True)
    results = [
        {
            "filePath": str(repo / f"f{i}.ts"),
            "messages": [
                {"ruleId": None, "fatal": True, "line": 0, "column": 0}
                | {"message": NOT_FOUND.format(repo / f"f{i}.ts")}
            ]
            if i < n_bad
            else [],
        }
        for i in range(n_files)
    ]

    def fake(cmd, *a, **k):
        if "-o" not in cmd:  # git ls-files: not a repo → lint "."
            return proc(rc=128)
        Path(cmd[cmd.index("-o") + 1]).write_text(json.dumps(results))
        return proc(rc=1)

    monkeypatch.setattr(census, "run", fake)
    return census.adapter_eslint({"repo": repo, "tmp": tmp_path, "tools": tmp_path})


def test_eslint_tool_error_share_degrades_then_skips(monkeypatch, tmp_path):
    _, healthy = run_eslint(monkeypatch, tmp_path / "a", 10, 1)
    assert "degraded" not in healthy
    _, partial = run_eslint(monkeypatch, tmp_path / "b", 10, 2)
    assert partial["degraded"].startswith("eslint tool errors in 2/10 files")
    with pytest.raises(census.Skip, match="3/3 files.*not found by the project"):
        run_eslint(monkeypatch, tmp_path / "c", 3, 3)


def test_degraded_status_lands_in_meta_and_summary(monkeypatch, tmp_path):
    doc = stub_census(
        monkeypatch, tmp_path, "sh", {"shfmt": lambda ctx: ([], {"degraded": "why"})}
    )
    assert doc["meta"]["adapters"]["shfmt"]["status"] == "degraded"
    assert "adapter shfmt: degraded findings=0" in census.summary(doc)
    assert "— why" in census.summary(doc)


# ---------------------------------------------------------------- 4/5/6 knip, jscpd, sonarjs


def test_knip_code_config_still_gets_our_own_json(tmp_path):
    (tmp_path / "knip.ts").write_text("export default { rules: { exports: 'off' } };")
    cfg, src = census.knip_config(tmp_path, tmp_path)
    assert json.loads(cfg.read_text()) == {} and src.startswith("knip.ts not parsed")


def test_jscpd_drops_pairs_outside_the_source_scope(tmp_path):
    def side(name):
        return {"name": name, "start": 1, "end": 30}

    dups = [
        {"firstFile": side("src/a.py"), "secondFile": side(".venv/lib/x.py")},
        {"firstFile": side("src/a.py"), "secondFile": side("src/b.py")},
    ]
    stats = Counter()
    found = census.jscpd_findings(tmp_path, dups, stats, {"src/a.py", "src/b.py"})
    assert [f["symbol"] for f in found] == ["~src/b.py"]
    assert stats["out_of_scope"] == 1


SONAR = "Refactor this function to reduce its Cognitive Complexity from {} to the 15 allowed."


def sonar_rows(file, score):
    msgs = [
        {
            "ruleId": "max-lines-per-function",
            "line": 1,
            "column": 1,
            "message": "Function 'main' has too many lines (12). Maximum allowed is 0.",
        },
        {
            "ruleId": "sonarjs/cognitive-complexity",
            "line": 1,
            "column": 17,
            "message": SONAR.format(score),
        },
    ]
    stats = Counter()
    found = census.eslint_findings(
        Path("/r"), [{"filePath": f"/r/{file}", "messages": msgs}], stats
    )
    return found, stats


def test_sonarjs_cognitive_rows_use_the_judge_band_and_main_exemption():
    (judge,), _ = sonar_rows("src/a.ts", 24)
    assert judge["judge"] is True and judge["msg"] == "cognitive 24 > 15 (LLM judge)"
    assert judge["key"] == "src/a.ts::main@1"
    (ranked,), _ = sonar_rows("src/a.ts", 31)
    assert "judge" not in ranked and "(ranked)" in ranked["msg"]
    exempt, stats = sonar_rows("scripts/build.ts", 40)
    assert exempt == [] and stats["exempt_scripts_main"] == 1


# ---------------------------------------------------------------- 7/8 docs + not-built


def test_tools_typescript_class_column_matches_eslint_class():
    bad = []
    for ln in (REFS / "tools-typescript.md").read_text().splitlines():
        cells = ln.split("|")[1:-1]
        if len(cells) != 6:
            continue
        for tok in re.findall(r"`([^`]+)`", cells[0]):
            rule = tok.replace("…/", census.TSE)
            if (
                rule in census.ESLINT_CLASS
                and census.ESLINT_CLASS[rule] not in cells[4]
            ):
                bad.append((rule, cells[4].strip()))
    assert bad == []


def produced_classes():
    """String literals of census.py + its probe modules, minus the TIER / NOT_BUILT registries."""
    out = set()
    for mod in ("census.py", "py_test_smells.py", "bats_smells.py"):
        tree = ast.parse((HERE.parent / mod).read_text())
        skip = {
            id(n)
            for node in tree.body
            if isinstance(node, ast.Assign)
            and any(getattr(t, "id", "") in ("TIER", "NOT_BUILT") for t in node.targets)
            for n in ast.walk(node)
        }
        out |= {
            n.value
            for n in ast.walk(tree)
            if isinstance(n, ast.Constant)
            and isinstance(n.value, str)
            and id(n) not in skip
        }
    return out | {"py." + c.replace("_", "-") for c in census.SIMPLIFIER_RUNS}


def test_every_catalog_class_has_a_producer_or_a_not_built_row():
    catalog = (REFS / "catalog.md").read_text()
    classes = set(re.findall(r"^\| ([a-z][a-z0-9.-]*) \| \d \|", catalog, re.MULTILINE))
    not_built = {c for cls, _st, _w in census.NOT_BUILT.values() for c in cls}
    assert classes - produced_classes() - not_built == set()


def test_not_built_rows_by_stack_and_ts7_oxlint_row(tmp_path):
    ts = tmp_path / "node_modules/typescript"
    ts.mkdir(parents=True)
    (ts / "package.json").write_text('{"version": "7.0.1"}')
    rows = {r["adapter"]: r["reason"] for r in census.not_built_rows(tmp_path, "ts")}
    assert rows["oxlint"].startswith("oxlint path not built")
    assert rows["unbounded-select"].startswith("not built:")
    py = {r["adapter"] for r in census.not_built_rows(tmp_path, "py")}
    assert "rls_static" in py and "unbounded-select" not in py and "oxlint" not in py


# ---------------------------------------------------------------- 9 provision


def test_provision_never_returns_an_unverified_cache(monkeypatch, tmp_path):
    monkeypatch.setattr(census, "CACHE_ROOT", tmp_path)
    monkeypatch.setattr(census, "lock_hash", lambda: "h")
    monkeypatch.setattr(census.shutil, "which", lambda _: "npm")
    monkeypatch.setattr(census.shutil, "copy2", lambda *a: None)
    monkeypatch.setattr(census, "run", lambda *a, **k: proc())
    (tmp_path / "tools-h").mkdir()
    (tmp_path / "tools-h" / "half-built").write_text("")  # non-empty: rename fails
    stale = tmp_path / "tools-h.stage-old"
    stale.mkdir()
    old = time.time() - 7200
    os.utime(stale, (old, old))
    with pytest.raises(census.Skip, match="unverified"):
        census.provision()
    assert not stale.exists()
    assert [p.name for p in tmp_path.iterdir()] == ["tools-h"]


def test_main_refuses_a_non_git_target(tmp_path, monkeypatch):
    ran = []
    monkeypatch.setattr(census, "census", lambda *a: ran.append(a) or {})
    with pytest.raises(SystemExit) as e:
        census.main([str(tmp_path)])
    assert e.value.code == 2 and not ran
