#!/usr/bin/env python3
"""Scrub runner: one rewrite per repo, then the gate.

rewrite.py --manifest M SRC_URL --denylist P [--rewrites R] [--gitleaks-config C] [--out DIR] [--map-out F]
exit = the gate's (0/1), 2 tool/input error; --denylist / --rewrites fall back to env SANITIZE_DENYLIST /
SANITIZE_REWRITES, neither -> exit 2 (--rewrites only when the manifest keeps global_rewrites = true);
--gitleaks-config passes through to the gate (unset: the gate's default).
F = old<TAB>new, SRC commit -> OUT commit (filter-repo map, then the optional history step's map); commits
pruned by filter-repo or reachable only from DROPPED refs are absent.
The history step (HISTORY_REWRITE beside this file) and the history-policy module are optional: absent
step -> skipped with a one-line note (F is then the filter-repo map alone); absent module -> no own-identity check.
"""

import argparse
import functools
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import sanitize_lib as sl

HERE = Path(__file__).resolve().parent
TOOLS = ("git", "git-filter-repo", "gitleaks", "pdftotext")
DROPPED = ("refs/pull/", "refs/notes/", "refs/replace/", "refs/remotes/")
# optional sibling: `HISTORY_REWRITE MIRROR --map-out F` rewrites history in place, F = old<TAB>new
HISTORY_REWRITE = "history_rewrite.py"
CALLBACK = """import re
for p, r in {rules!r} if {arg} is not None else ():
  {arg} = re.sub(p, r, {arg})
return {arg}"""


def git_env():
    """os.environ minus GIT_DIR; replace refs ignored so every read sees the real objects."""
    env = {k: v for k, v in os.environ.items() if k != "GIT_DIR"}
    return {**env, "GIT_NO_REPLACE_OBJECTS": "1"}


def git(repo, *a, inp=None):
    r = subprocess.run(
        ["git", "-C", str(repo), *a],
        input=inp,
        env=git_env(),
        capture_output=True,
        text=True,
    )
    if r.returncode:
        raise sl.InputError(f"git {' '.join(a)}: {r.stderr.strip()}")
    return r.stdout


def rules(m, rewrites=None):
    """[(pattern, replacement)] as str: manifest [[replace]] first, then global rewrites."""
    out = [(t["pattern"], t["with"]) for t in m["replace"]]
    if m["global_rewrites"]:
        path = sl.required_path(rewrites, "--rewrites", "SANITIZE_REWRITES")
        out += [(rx.pattern, repl) for rx, repl in sl.load_rewrites(path)]
    for p, r in out:
        if re.search("[\r\n]", p + r) or "==>" in r:
            raise sl.InputError(f"replace rule {p!r}: CR/LF or '==>' in replacement")
    return out


def mailmap(m, manifest):
    """Absolute mailmap path (relative to the manifest dir) or None; unreadable -> InputError."""
    if "mailmap" not in m:
        return None
    path = (Path(manifest).resolve().parent / m["mailmap"]).resolve()
    try:
        path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        raise sl.InputError(f"mailmap {path}: {e}") from None
    return path


def rename(name, brules):
    """A ref name (bytes) through the replace rules: same loop, same order as CALLBACK."""
    for p, r in brules:
        name = re.sub(p, r, name)
    return name


def ref_names(names, brules):
    """{ref: name after the refname callback}; two refs mapping to one name -> InputError."""
    out, seen = {}, {}
    for n in names:
        new = rename(n.encode(), brules).decode()
        if new in seen:
            raise sl.InputError(
                f"replace rules collide refs {seen[new]} + {n} -> {new}"
            )
        out[n] = seen[new] = new
    return out


def idents(repo, shas=None):
    """{commit: (author email, committer email)} over --all, or over `shas`; mailmap ignored."""
    a = ["log", "--no-mailmap", "--format=%H%x00%ae%x00%ce"]
    if shas is None:
        return _idents(git(repo, *a, "--all"))
    return _idents(
        git(repo, *a, "--no-walk", "--stdin", inp="".join(f"{s}\n" for s in shas))
    )


def _idents(text):
    return {h: (ae, ce) for h, ae, ce in (ln.split("\0") for ln in text.splitlines())}


def taggers(repo):
    """{annotated tag ref: tagger email}."""
    fmt = "--format=%(refname)%00%(objecttype)%00%(taggeremail:trim)"
    rows = (
        ln.split("\0")
        for ln in git(repo, "for-each-ref", fmt, "refs/tags").splitlines()
    )
    return {ref: email for ref, kind, email in rows if kind == "tag"}


def check_own(repo, old_ids, old_tags, names):
    """Any author/committer/tagger whose own-ness flipped across filter-repo -> InputError.

    Returns (kept commit-map pairs, commit-map row count incl. pruned).

    Pairs come from filter-repo's commit-map (ref-map writes 0{40} for a renamed ref, so tags pair by
    `names`); own identity is read as the optional steps + gate read it: `user.email` with GIT_DIR=repo."""
    meta = Path(repo, "filter-repo")
    rows = [ln.split() for ln in (meta / "commit-map").read_text().splitlines()[1:]]
    pairs = [(old, new) for old, new in rows if new.strip("0")]
    new_ids = idents(repo, [new for _, new in pairs]) if pairs else {}
    new_tags = taggers(repo)
    mod, prev = sl.history_step(), os.environ.get("GIT_DIR")
    flips = []
    if mod is not None:  # no history-policy module installed -> no own identity to keep
        os.environ["GIT_DIR"] = str(repo)
        try:
            me = functools.cache(mod.is_own)
            flips = [
                old
                for old, new in pairs
                if [*map(me, old_ids[old])] != [*map(me, new_ids[new])]
            ]
            flips += [
                ref
                for ref, email in old_tags.items()
                if names[ref] not in new_tags or me(email) != me(new_tags[names[ref]])
            ]
        finally:
            os.environ.pop("GIT_DIR")
            if prev is not None:
                os.environ["GIT_DIR"] = prev
    if flips:
        raise sl.InputError(f"filter-repo changed own-ness of {flips[0][:12]}")
    shutil.rmtree(meta)  # holds pre-scrub ref names
    return pairs, len(rows)


def refs(repo):
    return git(repo, "for-each-ref", "--format=%(refname)").split()


def trees(repo):
    return {
        r: git(repo, "rev-parse", "--verify", "-q", f"{r}^{{tree}}").strip()
        for r in refs(repo)
    }


def drift(before, after):
    """Refs whose tree differs between two `trees()` snapshots (added/removed refs included)."""
    return sorted(
        r for r in before.keys() | after.keys() if before.get(r) != after.get(r)
    )


def count(repo):
    return int(git(repo, "rev-list", "--all", "--count"))


def filter_repo(out, m, manifest, tmp, rewrites):
    rs = rules(m, rewrites)
    text = Path(tmp, "replace.txt")
    text.write_text("".join(f"regex:{p}==>{r}\n" for p, r in rs), encoding="utf-8")
    cmd = ["git", "filter-repo", "--force", "--quiet"]
    paths = m["drop_paths"] + m["companion_paths"]
    if paths:
        cmd += ["--invert-paths", *(a for p in paths for a in ("--path-glob", p))]
    cmd += ["--replace-text", str(text), "--replace-message", str(text)]
    if mm := mailmap(m, manifest):
        cmd += ["--mailmap", str(mm)]
    brules = [(p.encode(), r.encode()) for p, r in rs]
    names = ref_names(refs(out), brules)
    old_ids, old_tags = idents(out), taggers(out)
    for arg in ("filename", "refname"):
        cmd += [f"--{arg}-callback", CALLBACK.format(rules=brules, arg=arg)]
    r = subprocess.run(cmd, cwd=out, env=git_env(), capture_output=True, text=True)
    if r.returncode:
        raise sl.InputError(f"git filter-repo: {r.stderr.strip()}")
    if sorted(refs(out)) != sorted(names.values()):
        raise sl.InputError(
            f"refs after filter-repo != mapped refs {sorted(names.values())}"
        )
    return check_own(out, old_ids, old_tags, names)


def step(script, *a):
    """Run a sibling script; its stdout passes through; returns its exit code."""
    r = subprocess.run([sys.executable, str(HERE / script), *a])
    return r.returncode


def main(argv=None):
    ap = argparse.ArgumentParser(description="scrub runner (one rewrite)")
    ap.add_argument("--manifest", required=True)
    ap.add_argument("src")
    ap.add_argument("--out")
    ap.add_argument("--denylist", default=os.environ.get("SANITIZE_DENYLIST"))
    ap.add_argument("--rewrites", default=os.environ.get("SANITIZE_REWRITES"))
    ap.add_argument("--gitleaks-config")
    ap.add_argument("--map-out")
    args = ap.parse_args(argv)
    map_out = Path(args.map_out).resolve() if args.map_out else None
    if map_out and map_out.exists():
        raise sl.InputError(f"--map-out {map_out} exists")
    if missing := [t for t in TOOLS if not shutil.which(t)]:
        raise sl.InputError(f"missing tool(s): {', '.join(missing)}")
    denylist = sl.required_path(args.denylist, "--denylist", "SANITIZE_DENYLIST")
    m = sl.load_manifest(args.manifest)
    sl.check_companions(m)
    rules(m, args.rewrites)  # fail closed before any clone
    out = Path(args.out or Path(tempfile.gettempdir(), "sanitize", f"{m['repo']}.git"))
    out = out.resolve()
    src = str(Path(args.src).resolve()) if Path(args.src).exists() else args.src
    if out.exists():
        raise sl.InputError(f"--out {out} exists")
    out.parent.mkdir(parents=True, exist_ok=True)
    ok = False
    try:
        git(out.parent, "clone", "-q", "--mirror", src, str(out))
        drop = [r for r in refs(out) if r.startswith(DROPPED)]
        git(out, "update-ref", "--stdin", inp="".join(f"delete {r}\n" for r in drop))
        n = count(out)
        with tempfile.TemporaryDirectory(prefix="sanitize-rewrite-") as tmp:
            pairs, rows = filter_repo(out, m, args.manifest, tmp, args.rewrites)
            if rows != n:
                raise sl.InputError(f"filter-repo commit-map has {rows} of {n} commits")
            before = trees(out)
            if (HERE / HISTORY_REWRITE).is_file():
                smap_f = Path(tmp, "smap.tsv")
                if step(HISTORY_REWRITE, str(out), "--map-out", str(smap_f)):
                    raise sl.InputError("history step failed")
                smap = sl.load_map(smap_f)
            else:
                print(
                    f"rewrite: {HISTORY_REWRITE} not installed, step skipped",
                    flush=True,
                )
                smap = {new: new for _, new in pairs}
        if changed := drift(before, after := trees(out)):
            raise sl.InputError(f"history step changed ref tree(s): {changed}")
        for remote in git(out, "remote").split():
            git(out, "remote", "remove", remote)
        git(out, "reflog", "expire", "--expire=now", "--all")
        git(out, "gc", "-q", "--prune=now")
        print(f"rewrite: {n} -> {count(out)} commits, {len(after)} refs", flush=True)
        if map_out:
            sl.write_map(map_out, {old: smap[new] for old, new in pairs})
            print(
                f"rewrite: map {len(pairs)} kept, {n - len(pairs)} pruned", flush=True
            )
        ok = True
    finally:
        if not ok:
            shutil.rmtree(out, ignore_errors=True)
    print(f"rewrite: out {out}", flush=True)
    gate = [
        "gate.py",
        str(out),
        "--manifest",
        args.manifest,
        "--denylist",
        denylist,
    ]
    if args.gitleaks_config:
        gate += ["--gitleaks-config", str(Path(args.gitleaks_config).resolve())]
    if (rc := step(*gate)) not in (0, 1):
        shutil.rmtree(out, ignore_errors=True)  # never leave an unchecked mirror
        if map_out:
            map_out.unlink(missing_ok=True)
    return rc


def run(fn):
    try:
        return fn()
    except (sl.InputError, OSError) as e:
        print(f"rewrite: ERROR {e}", file=sys.stderr)
        return 2
    except SystemExit as e:  # the history module exits with a message on git failure
        if not isinstance(e.code, str):
            raise
        print(f"rewrite: ERROR {e.code}", file=sys.stderr)
        return 2
    except Exception as e:  # any crash is a tool error (2), never a hit (1)
        print(f"rewrite: ERROR {type(e).__name__}: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(run(main))
