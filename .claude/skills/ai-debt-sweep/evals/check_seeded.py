#!/usr/bin/env python3
"""Prove the seeded-ts answer key: every planted item fires in the census, every decoy stays silent.

Usage: check_seeded.py [--fixture DIR] [--key JSON] [--keep] [--allow-extra]
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
CENSUS = HERE.parent / "scripts" / "census.py"
GIT_ID = ["-c", "user.name=seed", "-c", "user.email=seed@localhost"]
GIT_QUIET = ["-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null"]


def files_of(item: dict) -> set[str]:
    f = item["file"]
    return set(f) if isinstance(f, list) else {f}


def matches(item: dict, cls: str, findings: list[dict]) -> list[dict]:
    """Planted: class + file (+ symbol when keyed). Decoy (no `class` key): class + file, any symbol."""
    want = files_of(item)
    sym = item.get("symbol") if "class" in item else None
    return [
        f
        for f in findings
        if f["class"] == cls
        and f["file"] in want
        and (sym is None or f.get("symbol") == sym)
    ]


def run_census(fixture: Path, work: Path) -> dict:
    repo = work / "repo"
    shutil.copytree(fixture, repo)
    for cmd in (
        ["init", "-q"],
        ["add", "-A"],
        [*GIT_ID, *GIT_QUIET, "commit", "-qm", "seed"],
    ):
        subprocess.run(["git", "-C", str(repo), *cmd], check=True)
    out = work / "census.json"
    r = subprocess.run(
        [sys.executable, str(CENSUS), str(repo), "--stack", "ts", "--out", str(out)],
        capture_output=True,
        text=True,
        timeout=900,
    )
    if r.returncode != 0 or not out.exists():
        sys.exit(f"FAIL census exit {r.returncode}: {(r.stderr or r.stdout)[-400:]}")
    return json.loads(out.read_text())


def check(doc: dict, key: dict, allow_extra: bool) -> int:
    findings = doc["findings"]
    fails = 0
    accounted: set[int] = set()
    for p in key["planted"]:
        hit = matches(p, p["class"], findings)
        accounted |= {id(f) for f in hit}
        ok = bool(hit)
        fails += not ok
        print(
            f"{'PASS' if ok else 'FAIL'} {p['id']} planted {p['class']} {sorted(files_of(p))} ({len(hit)} finding(s))"
        )
    for d in key["decoys"]:
        cls = d["resembles"]
        hit = matches(d, cls, findings)
        live = any(f["class"] == cls for f in findings)  # detector ran and can fire
        ok = live and not hit
        fails += not ok
        why = (
            "detector produced 0 findings repo-wide"
            if not live
            else f"{len(hit)} finding(s)"
        )
        print(f"{'PASS' if ok else 'FAIL'} {d['id']} decoy {cls} {d['file']} ({why})")
    extra = [f for f in findings if id(f) not in accounted]
    for f in extra:
        print(
            f"{'INFO' if allow_extra else 'FAIL'} unplanted {f['class']} {f['file']}:{f['line']} {f['symbol']}"
        )
    fails += 0 if allow_extra else len(extra)
    n = len(key["planted"])
    fired = n - sum(not matches(p, p["class"], findings) for p in key["planted"])
    print(
        f"{'PASS' if not fails else 'FAIL'}: {fired}/{n} planted fire, {len(extra)} unplanted, {fails} failure(s)"
    )
    return 1 if fails else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    ap.add_argument("--fixture", type=Path, default=HERE / "files" / "seeded-ts")
    ap.add_argument("--key", type=Path, default=HERE / "answer_key.json")
    ap.add_argument(
        "--keep", action="store_true", help="keep the temp repo + census.json"
    )
    ap.add_argument(
        "--allow-extra",
        action="store_true",
        help="unplanted findings are INFO, not FAIL",
    )
    a = ap.parse_args(argv)
    key = json.loads(a.key.read_text())
    work = Path(tempfile.mkdtemp(prefix="seeded-ts-"))
    try:
        return check(run_census(a.fixture.resolve(), work), key, a.allow_extra)
    finally:
        if a.keep:
            print(f"kept {work}")
        else:
            shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
