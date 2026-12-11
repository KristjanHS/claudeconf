#!/usr/bin/env python3
"""Fold-proof portfolio blocks: each repo's CI gates, by name, read from its HEAD tree.

A gate is a workflow that runs on push, pull request or merge queue. One that runs only on push
(a tag release, a scan of main) checks a change after it is pushed and cannot block it. The blocks
carry no test, release or commit counts.

Usage: agentic_stats.py --config PATH [--repo NAME ...] [--hub FILE] [--check] [--skip-missing].
Exit 0 ok/fresh, 1 stale block (--check), 2 input error.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path

import yaml

# Sibling import that survives `python3 -I` and by-path importlib loads (tests).
sys.path.insert(0, str(Path(__file__).resolve().parent))
from marker_block import MarkerError, has_markers, replace_between  # noqa: E402

WORKFLOWS = ".github/workflows"
GATE_TRIGGERS = {"push", "pull_request", "merge_group"}
CI_DEFINITION = (
    "workflows triggered on push / pull_request / merge_group;"
    " schedule- or dispatch-only ops jobs excluded;"
    " one that runs only on push checks a change after it is pushed and cannot block it"
)
BOOL_KEYS = {"hub"}
ALLOWED_KEYS = {"name", "path", "hub", "url", "about"}
BLOCK_MARKERS = ("<!-- agentic-stats:start -->", "<!-- agentic-stats:end -->")
HUB_MARKERS = ("<!-- agentic-portfolio:start -->", "<!-- agentic-portfolio:end -->")


class InputError(Exception):
    """Bad config or repo state; main() maps it to exit 2."""


@dataclass
class Repo:
    name: str
    path: Path
    hub: bool = False
    url: str | None = None
    about: str | None = None  # the hub line's description
    present: bool = True  # False: path absent and --skip-missing given


@dataclass
class Gate:
    name: str  # the workflow's `name:`, else its file name
    file: str  # path from the repo root
    triggers: list[str]  # the gate triggers it has, sorted


def _git(repo: Path, *args: str, text: bool = True) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(
            ["git", "-C", str(repo), *args], capture_output=True, text=text
        )
    except OSError as e:
        raise InputError(f"cannot run git: {e}") from e


def _check_types(entry: dict, where: Path) -> None:
    label = entry.get("name", "?")
    for key, value in entry.items():
        if key in BOOL_KEYS:
            ok, kind = isinstance(value, bool), "true/false"
        else:
            ok, kind = isinstance(value, str), "a string"
        if not ok:
            raise InputError(f"{where}: {label}: {key} must be {kind}, got {value!r}")


def load_config(path: Path, skip_missing: bool = False) -> list[Repo]:
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as e:
        raise InputError(f"cannot read config {path}: {e}") from e
    entries = data.get("repo")
    if not isinstance(entries, list) or not entries:
        raise InputError(f"{path}: no [[repo]] entries")
    repos = []
    for entry in entries:
        unknown = set(entry) - ALLOWED_KEYS
        if unknown:
            raise InputError(f"{path}: unknown key(s) {sorted(unknown)}")
        if "name" not in entry or "path" not in entry:
            raise InputError(f"{path}: every [[repo]] needs name and path")
        _check_types(entry, path)
        repo_path = Path(entry["path"]).expanduser()
        if not repo_path.is_absolute():
            repo_path = (path.parent / repo_path).resolve()
        fields = {k: v for k, v in entry.items() if k != "path"}
        if skip_missing and not repo_path.exists():
            print(f"skip: {entry['name']} is not on disk", file=sys.stderr)
            repos.append(Repo(path=repo_path, present=False, **fields))
            continue
        if _git(repo_path, "rev-parse", "--verify", "-q", "HEAD").returncode != 0:
            raise InputError(
                f"{entry['name']}: not a git repo with a HEAD: {entry['path']}"
            )
        repos.append(Repo(path=repo_path, **fields))
    return repos


def _workflow_triggers(doc: object) -> set[str]:
    if not isinstance(doc, dict):
        raise ValueError("top level is not a mapping")
    # YAML 1.1 parses a bare `on:` key as boolean True
    on = doc.get("on", doc.get(True))
    if isinstance(on, str):
        return {on}
    if isinstance(on, list):
        return {str(t) for t in on}
    if isinstance(on, dict):
        return {str(t) for t in on}
    return set()


def ci_gates(repo: Path) -> list[Gate]:
    res = _git(repo, "ls-tree", "-r", "--name-only", "HEAD", "--", WORKFLOWS)
    gates = []
    for file in res.stdout.splitlines():
        if not file.endswith((".yml", ".yaml")):
            continue
        body = _git(repo, "show", f"HEAD:{file}").stdout
        try:
            doc = yaml.safe_load(body)
            triggers = _workflow_triggers(doc) & GATE_TRIGGERS
        except (yaml.YAMLError, ValueError) as e:
            raise InputError(f"{repo}: malformed workflow {file}: {e}") from e
        if triggers:
            name = doc.get("name")
            if not isinstance(name, str) or not name.strip():
                name = Path(file).name
            gates.append(Gate(name.strip(), file, sorted(triggers)))
    return gates


def _row(cells: list[str]) -> str:
    """GFM splits a cell on `|` even inside backticks, so escape it."""
    return "| " + " | ".join(c.replace("|", r"\|") for c in cells) + " |"


def render_block(gates: list[Gate]) -> str:
    if not gates:
        return f"No CI gates ({CI_DEFINITION}).\n"
    lines = ["| CI gate | Workflow | Runs on |", "|---|---|---|"]
    lines += [
        _row([g.name, f"[`{Path(g.file).name}`]({g.file})", ", ".join(g.triggers)])
        for g in gates
    ]
    return "\n".join(lines) + f"\n\nCI gates: {CI_DEFINITION}.\n"


def render_hub(stats: list[tuple[Repo, list[Gate]]]) -> str:
    lines = []
    for repo, gates in stats:
        name = f"[{repo.name}]({repo.url})" if repo.url else repo.name
        about = f", {repo.about}" if repo.about else ""
        names = ", ".join(g.name for g in gates) or "none"
        lines.append(f"- {name}{about}. CI gates: {names}")
    return "\n".join(lines) + f"\n\nCI gates: {CI_DEFINITION}.\n"


def check_repo_block(repo: Repo, gates: list[Gate]) -> bool:
    """True when the repo README's block is fresh (or the README has no markers)."""
    readme = repo.path / "README.md"
    try:
        text = readme.read_bytes().decode("utf-8") if readme.exists() else ""
    except (OSError, UnicodeDecodeError) as e:
        raise InputError(f"cannot read {readme}: {e}") from e
    if not has_markers(text, BLOCK_MARKERS):
        print(f"skip: {repo.name} has no agentic-stats markers", file=sys.stderr)
        return True
    try:
        fresh = replace_between(text, *BLOCK_MARKERS, render_block(gates))
    except MarkerError as e:
        raise InputError(f"{readme}: {e}") from e
    if fresh != text:
        print(f"stale: {readme}", file=sys.stderr)
        return False
    return True


def run_hub(hub: Path, repos: list[Repo], check: bool) -> int:
    try:
        text = hub.read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError) as e:
        raise InputError(f"cannot read hub {hub}: {e}") from e
    missing = [r.name for r in repos if r.hub and not r.present]
    if missing:
        print(f"skip: hub {hub} needs {', '.join(missing)}", file=sys.stderr)
        return 0
    body = render_hub([(r, ci_gates(r.path)) for r in repos if r.hub])
    try:
        fresh = replace_between(text, *HUB_MARKERS, body)
    except MarkerError as e:
        raise InputError(f"{hub}: {e}") from e
    if fresh == text:
        return 0
    if check:
        print(f"stale: {hub}", file=sys.stderr)
        return 1
    try:
        hub.write_bytes(fresh.encode("utf-8"))
    except OSError as e:
        raise InputError(f"cannot write hub {hub}: {e}") from e
    print(f"updated: {hub}", file=sys.stderr)
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Each repo's CI gates, by name.")
    ap.add_argument("--config", required=True, type=Path)
    ap.add_argument(
        "--repo", action="append", default=[], help="only this repo name (repeatable)"
    )
    ap.add_argument("--hub", type=Path, help="write the portfolio table into FILE")
    ap.add_argument(
        "--check", action="store_true", help="exit 1 if a block is stale; write nothing"
    )
    ap.add_argument(
        "--skip-missing",
        action="store_true",
        help="skip repos whose path is absent (and the hub, if it needs one)",
    )
    args = ap.parse_args(argv)
    try:
        repos = load_config(args.config, args.skip_missing)
        unknown = set(args.repo) - {r.name for r in repos}
        if unknown:
            raise InputError(f"--repo not in config: {sorted(unknown)}")
        if args.hub:
            if args.repo:
                raise InputError("--hub renders the whole portfolio; drop --repo")
            return run_hub(args.hub, repos, args.check)
        stale = False
        for repo in repos:
            if (args.repo and repo.name not in args.repo) or not repo.present:
                continue
            gates = ci_gates(repo.path)
            if args.check:
                stale |= not check_repo_block(repo, gates)
            else:
                print(f"### {repo.name}\n\n{render_block(gates)}")
    except (InputError, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    return 1 if stale else 0


if __name__ == "__main__":
    sys.exit(main())
