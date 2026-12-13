"""Engine ports: removed_guards.py (C-B4c normalisation) + tsm-ls.cjs (ts-morph from the tool cache)."""

import importlib
import os
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent
sys.path.insert(0, str(SCRIPTS))

census = importlib.import_module("census")
removed_guards = importlib.import_module("removed_guards")


def diff(old: str, new: str, name: str = "src/a.ts") -> list[str]:
    return [f"--- a/{name}\n", f"+++ b/{name}\n", f"-{old}\n", f"+{new}\n"]


def test_removed_guard_flags_a_lost_atom_and_a_lost_throw():
    rep = removed_guards.scan(
        diff("  if (!user.isAdmin) throw new Error('no');", "  doIt();")
    )
    assert rep == [{"file": "src/a.ts", "lost": ["throw", "user.isAdmin"]}]


def test_added_argument_and_filter_moved_guard_are_not_losses():
    assert (
        removed_guards.scan(
            diff("  if (isProvisional(p)) {", "  if (isProvisional(p, id)) {")
        )
        == []
    )
    assert (
        removed_guards.scan(
            diff(
                "  if (p.runAt === undefined) continue;",
                "  const xs = ps.filter((p) => p.runAt === undefined);",
            )
        )
        == []
    )


def test_unbalanced_brace_atom_is_dropped():
    assert removed_guards.atoms("  render(o, runAt} ? a : b);") == []


def tsm(args, cwd, env=None):
    return subprocess.run(
        ["node", str(SCRIPTS / "tsm-ls.cjs"), *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        env={**os.environ, **(env or {})},
        check=False,
    )


@pytest.fixture
def tsproj(tmp_path):
    if not (census.CACHE_ROOT / f"tools-{census.lock_hash()}" / ".ok").exists():
        pytest.skip("tool cache not provisioned")
    (tmp_path / "tsconfig.json").write_text(
        # es5 lib only: the default DOM lib costs ~1.5 s of type-checking per tsm-ls run
        '{"compilerOptions":{"strict":true,"target":"es2022","lib":["es5"],"types":[]},"include":["*.ts"]}\n'
    )
    src = (
        "export function area(w: number, h: number): number {\n  return w * h + 1;\n}\n"
    )
    (tmp_path / "a.ts").write_text(src)
    return tmp_path, src


def test_tsm_ls_extracts_and_dry_run_writes_nothing(tsproj):
    root, src = tsproj
    base = ["tsconfig.json", "a.ts", "2:10", "2:15"]
    listed = tsm(base, root)
    assert '"action":"constant_scope_0"' in listed.stdout
    dry = tsm(
        [*base, "Extract Symbol", "constant_scope_0", "--rename", "prod", "--dry"], root
    )
    assert dry.returncode == 0 and (root / "a.ts").read_text() == src
    tsm([*base, "Extract Symbol", "constant_scope_0", "--rename", "prod"], root)
    assert "return prod + 1;" in (root / "a.ts").read_text()


def test_tsm_ls_fails_loudly_without_the_tool_cache(tsproj, tmp_path_factory):
    root, _ = tsproj
    empty = tmp_path_factory.mktemp("nocache")
    r = tsm(
        ["tsconfig.json", "a.ts", "2:10", "-"],
        root,
        env={"AI_DEBT_SWEEP_CACHE": str(empty)},
    )
    assert r.returncode == 1 and "ts-morph not provisioned" in r.stderr
