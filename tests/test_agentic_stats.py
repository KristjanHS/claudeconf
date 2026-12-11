"""scripts/agentic_stats.py against throwaway git repos."""

from __future__ import annotations

import importlib.util
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import REPO_ROOT

_spec = importlib.util.spec_from_file_location(
    "agentic_stats", REPO_ROOT / "scripts" / "agentic_stats.py"
)
assert _spec is not None and _spec.loader is not None
stats = importlib.util.module_from_spec(_spec)
sys.modules["agentic_stats"] = stats
_spec.loader.exec_module(stats)


def git(repo: Path, *args: str) -> None:
    # Hermetic: the user's global hooks/signing must not fire in throwaway repos.
    env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
    subprocess.run(
        ["git", "-C", str(repo), *args], check=True, capture_output=True, env=env
    )


def commit(repo: Path, files: dict[str, str], msg: str = "c") -> None:
    for rel, body in files.items():
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(body)
    git(repo, "add", "-A")
    git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", msg)


def make_repo(tmp_path: Path, files: dict[str, str], name: str = "r") -> Path:
    repo = tmp_path / name
    git(tmp_path, "init", "-q", str(repo))
    commit(repo, files)
    return repo


def write_config(tmp_path: Path, body: str) -> Path:
    cfg = tmp_path / "cfg.toml"
    cfg.write_text(body)
    return cfg


WF = ".github/workflows/"
WORKFLOWS = {
    WF + "push.yml": "name: Tests\non:\n  push:\n    branches: [main]\njobs: {}\n",
    WF
    + "pr.yml": "on:\n  pull_request:\n  schedule:\n    - cron: '0 0 * * *'\njobs: {}\n",
    WF
    + "cron.yml": "name: Nightly\non:\n  schedule:\n    - cron: '0 0 * * *'\njobs: {}\n",
    WF + "manual.yml": "name: Manual\non: workflow_dispatch\njobs: {}\n",
    WF + "list.yml": "name: Lint\non: [push, pull_request]\njobs: {}\n",
    WF + "str.yaml": "name: '  '\non: push\njobs: {}\n",
    WF + "quoted.yml": 'name: Queue\n"on":\n  merge_group:\njobs: {}\n',
    WF + "README.md": "name: Docs\non: push\n",
}


def test_ci_gates_names_files_and_triggers(tmp_path):
    repo = make_repo(tmp_path, WORKFLOWS)
    gates = [(g.name, g.file, g.triggers) for g in stats.ci_gates(repo)]
    # cron + manual have no gate trigger; non-yaml ignored; a missing or blank
    # `name:` falls back to the file name; only gate triggers are listed.
    assert gates == [
        ("Lint", WF + "list.yml", ["pull_request", "push"]),
        ("pr.yml", WF + "pr.yml", ["pull_request"]),
        ("Tests", WF + "push.yml", ["push"]),
        ("Queue", WF + "quoted.yml", ["merge_group"]),
        ("str.yaml", WF + "str.yaml", ["push"]),
    ]


def test_ci_gates_none(tmp_path, capsys):
    repo = make_repo(tmp_path, {"a.txt": "x\n"})
    assert stats.ci_gates(repo) == []
    cfg = write_config(tmp_path, f'[[repo]]\nname = "a"\npath = "{repo.name}"\n')
    assert stats.main(["--config", str(cfg)]) == 0
    assert "No CI gates (workflows triggered on push" in capsys.readouterr().out


def test_block_names_gates_and_carries_no_counts(tmp_path, capsys):
    repo = make_repo(tmp_path, WORKFLOWS)
    cfg = write_config(tmp_path, f'[[repo]]\nname = "demo"\npath = "{repo.name}"\n')
    assert stats.main(["--config", str(cfg)]) == 0
    out = capsys.readouterr().out
    assert "### demo" in out
    rows = [ln for ln in out.splitlines() if ln.startswith("|")]
    assert rows[0] == "| CI gate | Workflow | Runs on |"
    assert (
        rows[2]
        == "| Lint | [`list.yml`](.github/workflows/list.yml) | pull_request, push |"
    )
    assert len(rows) == 2 + 5
    # Names only: no cell anywhere in the block is a bare number.
    cells = [c.strip() for ln in rows for c in ln.strip("|").split("|")]
    assert not [c for c in cells if re.fullmatch(r"[+-]?\d+", c)]
    assert "CI gates: workflows triggered on push" in out


@pytest.mark.parametrize(
    "body, needle",
    [
        ('[[repo]]\nname = "a"\npath = "missing"\n', "not a git repo"),
        ('[[repo]]\nname = "a"\npath = "r"\ntypo = 1\n', "unknown key"),
        # the old count keys are gone, not silently ignored
        (
            '[[repo]]\nname = "a"\npath = "r"\nlangs = ["py"]\n',
            "unknown key(s) ['langs']",
        ),
        (
            '[[repo]]\nname = "a"\npath = "r"\nrelease_pattern = ["v*"]\n',
            "unknown key(s) ['release_pattern']",
        ),
        ('title = "x"\n', "no [[repo]]"),
        ('[[repo]]\nname = "a"\npath = "r"\nhub = "false"\n', "a: hub must be"),
        ('[[repo]]\nname = "a"\npath = "r"\nurl = 1\n', "a: url must be"),
    ],
)
def test_bad_config_exits_2(tmp_path, capsys, body, needle):
    make_repo(tmp_path, {"a.txt": "x\n"})
    cfg = write_config(tmp_path, body)
    assert stats.main(["--config", str(cfg)]) == 2
    assert needle in capsys.readouterr().err


def test_example_config_runs(capsys):
    assert (
        stats.main(
            ["--config", str(REPO_ROOT / "scripts" / "agentic-stats.example.toml")]
        )
        == 0
    )
    assert "| Tests | [`tests.yml`]" in capsys.readouterr().out


def test_malformed_workflow_exits_2(tmp_path, capsys):
    repo = make_repo(tmp_path, {".github/workflows/bad.yml": "on: [push\n"})
    cfg = write_config(tmp_path, f'[[repo]]\nname = "a"\npath = "{repo.name}"\n')
    assert stats.main(["--config", str(cfg)]) == 2
    assert "bad.yml" in capsys.readouterr().err


def test_ci_gates_head_only(tmp_path):
    repo = make_repo(tmp_path, WORKFLOWS)
    (repo / WF / "new.yml").write_text("name: Uncommitted\non: push\njobs: {}\n")
    assert "Uncommitted" not in [g.name for g in stats.ci_gates(repo)]


# replace_between/has_markers unit tests live in test_marker_block.py; the
# MarkerError -> exit 2 mapping is covered by the *_exits_2 tests below.
START, END = stats.BLOCK_MARKERS


def _check_setup(tmp_path: Path) -> tuple[Path, Path, str]:
    repo = make_repo(tmp_path, WORKFLOWS)
    cfg = write_config(tmp_path, f'[[repo]]\nname = "a"\npath = "{repo.name}"\n')
    block = stats.render_block(stats.ci_gates(stats.load_config(cfg)[0].path))
    return repo, cfg, block


def test_check_fresh_stale_and_skip(tmp_path, capsys):
    repo, cfg, block = _check_setup(tmp_path)
    assert stats.main(["--config", str(cfg), "--check"]) == 0
    assert "skip: a has no agentic-stats markers" in capsys.readouterr().err
    readme = repo / "README.md"
    readme.write_text(f"# a\n{START}\n{block}{END}\n")
    assert stats.main(["--config", str(cfg), "--check"]) == 0
    readme.write_text(readme.read_text().replace("| Lint |", "| Lint2 |"))
    assert stats.main(["--config", str(cfg), "--check"]) == 1
    assert "stale:" in capsys.readouterr().err


@pytest.mark.parametrize("tail", [f"{END}\n{END}\n", "no end marker\n"])
def test_check_bad_markers_exits_2(tmp_path, capsys, tail):
    repo, cfg, block = _check_setup(tmp_path)
    (repo / "README.md").write_text(f"{START}\n{block}{tail}")
    assert stats.main(["--config", str(cfg), "--check"]) == 2
    assert "README.md" in capsys.readouterr().err


def test_block_escapes_pipes_in_cells():
    gates = [stats.Gate("a | b", WF + "x.yml", ["push"])]
    table = stats.render_block(gates).splitlines()[:3]
    assert all(len(re.findall(r"(?<!\\)\|", line)) == 4 for line in table)


HUB_START, HUB_END = stats.HUB_MARKERS


def _hub_setup(tmp_path: Path) -> tuple[Path, Path]:
    pub = make_repo(tmp_path, WORKFLOWS, "pub")
    priv = make_repo(tmp_path, {"a.txt": "x\n"}, "priv")
    cfg = write_config(
        tmp_path,
        f'[[repo]]\nname = "pub"\npath = "{pub.name}"\nhub = true\n'
        'url = "https://example.invalid/pub"\nabout = "a test repo"\n'
        f'[[repo]]\nname = "priv"\npath = "{priv.name}"\n'
        f'[[repo]]\nname = "bare"\npath = "{priv.name}"\nhub = true\n',
    )
    hub = tmp_path / "HUB.md"
    hub.write_bytes(f"# hub\r\n{HUB_START}\r\n{HUB_END}\r\nafter\r\n".encode())
    return cfg, hub


def test_hub_write_then_check(tmp_path):
    cfg, hub = _hub_setup(tmp_path)
    assert stats.main(["--config", str(cfg), "--hub", str(hub), "--repo", "pub"]) == 2
    assert stats.main(["--config", str(cfg), "--hub", str(hub)]) == 0
    raw = hub.read_bytes()
    assert raw.startswith(f"# hub\r\n{HUB_START}".encode())
    assert raw.endswith(f"{HUB_END}\r\nafter\r\n".encode())
    lines = raw.decode().splitlines()
    assert (
        "- [pub](https://example.invalid/pub), a test repo."
        " CI gates: Lint, pr.yml, Tests, Queue, str.yaml" in lines
    )
    assert "- bare. CI gates: none" in lines
    assert f"CI gates: {stats.CI_DEFINITION}." in lines
    assert "priv" not in raw.decode()
    assert stats.main(["--config", str(cfg), "--hub", str(hub), "--check"]) == 0


def test_hub_check_stale_leaves_file_untouched(tmp_path):
    cfg, hub = _hub_setup(tmp_path)
    stats.main(["--config", str(cfg), "--hub", str(hub)])
    stale = hub.read_bytes().replace(b": Lint, ", b": Lint2, ")
    assert stale != hub.read_bytes()
    hub.write_bytes(stale)
    assert stats.main(["--config", str(cfg), "--hub", str(hub), "--check"]) == 1
    assert hub.read_bytes() == stale


def test_hub_without_markers_exits_2(tmp_path, capsys):
    cfg, hub = _hub_setup(tmp_path)
    hub.write_text("# hub, no markers\n")
    assert stats.main(["--config", str(cfg), "--hub", str(hub)]) == 2
    assert hub.read_text() == "# hub, no markers\n"


def test_skip_missing_skips_absent_repos_and_a_hub_that_needs_one(tmp_path, capsys):
    cfg, hub = _hub_setup(tmp_path)
    stale = make_repo(tmp_path, WORKFLOWS, "stale")
    (stale / "README.md").write_text(
        f"{stats.BLOCK_MARKERS[0]}\nold\n{stats.BLOCK_MARKERS[1]}\n"
    )
    with cfg.open("a") as f:
        f.write('[[repo]]\nname = "gone"\npath = "absent"\nhub = true\n')
        f.write('[[repo]]\nname = "stale"\npath = "stale"\n')
    before = hub.read_bytes()
    assert stats.main(["--config", str(cfg), "--check"]) == 2
    assert stats.main(["--config", str(cfg), "--check", "--skip-missing"]) == 1
    assert "stale: " in capsys.readouterr().err
    assert stats.main(["--config", str(cfg), "--skip-missing"]) == 0
    assert "### stale" in (out := capsys.readouterr().out) and "### gone" not in out
    hub_args = ["--config", str(cfg), "--hub", str(hub), "--skip-missing"]
    assert stats.main(hub_args) == 0
    assert stats.main([*hub_args, "--check"]) == 0
    assert "skip: hub" in capsys.readouterr().err
    assert hub.read_bytes() == before
