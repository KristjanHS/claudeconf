"""Shared loaders for the sanitation gate (gate.py) and scrub runner (rewrite.py)."""

import functools
import importlib.util
import os
import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
# optional history-policy module: installed by placing it (or a symlink to it) beside this file; the gate
# runs its `history --all` subcommand and calls flags(email, own, ts), the runner calls is_own(email)
HISTORY_STEP = Path(__file__).resolve().with_name("history_step.py")

TOP_KEYS = {
    "repo",
    "tier",
    "companion_var",
    "mailmap",
    "drop_paths",
    "companion_paths",
    "global_rewrites",
    "replace",
    "accept",
}
REPLACE_KEYS = {"pattern", "with"}
ACCEPT_KEYS = {"step", "rule", "path", "reason"}


class InputError(Exception):
    """Tool/input error — callers exit 2 (fail closed)."""


def write_map(path, cmap):
    """Commit map file: one `old<TAB>new` line per commit, sorted."""
    Path(path).write_text("".join(f"{o}\t{n}\n" for o, n in sorted(cmap.items())))


def load_map(path):
    try:
        return dict(ln.split("\t") for ln in Path(path).read_text().splitlines())
    except (OSError, ValueError) as e:
        raise InputError(f"map {path}: {e}") from None


@functools.cache
def history_step():
    """The optional history-policy module, or None when it is not installed at HISTORY_STEP."""
    if not HISTORY_STEP.is_file():
        return None
    spec = importlib.util.spec_from_file_location("history_step", HISTORY_STEP)
    if spec is None or spec.loader is None:
        raise InputError(f"cannot load {HISTORY_STEP}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _str(v, what):
    if not isinstance(v, str) or not v.strip():
        raise InputError(f"{what}: non-empty string required")
    return v


def _strs(v, what):
    if not isinstance(v, list):
        raise InputError(f"{what}: list of strings required")
    return [_str(x, what) for x in v]


def _tables(v, keys, what):
    if not isinstance(v, list) or not all(isinstance(t, dict) for t in v):
        raise InputError(f"{what}: array of tables required")
    for t in v:
        if t.keys() != keys:
            raise InputError(
                f"{what}: keys must be exactly {sorted(keys)}, got {sorted(t)}"
            )
    return v


def _regex(p, what):
    try:
        return re.compile(p)
    except re.error as e:
        raise InputError(f"{what}: bad regex: {e}") from None


def _glob(p, what):
    _str(p, what)
    if p.startswith("/") or p.count("[") != p.count("]"):
        raise InputError(f"{what}: bad glob {p!r} (repo-relative, balanced [])")
    return p


def load_manifest(path):
    try:
        m = tomllib.loads(Path(path).read_text())
    except (OSError, tomllib.TOMLDecodeError) as e:
        raise InputError(f"manifest {path}: {e}") from None
    if extra := m.keys() - TOP_KEYS:
        raise InputError(f"manifest: unknown key(s) {sorted(extra)}")
    _str(m.get("repo"), "repo")
    if m.get("tier") == "C":
        raise InputError("tier C is an export, not a rewrite")
    if m.get("tier") not in ("A", "B"):
        raise InputError(f"tier: 'A' or 'B' required, got {m.get('tier')!r}")
    for k in ("companion_var", "mailmap"):
        if k in m:
            _str(m[k], k)
    for k in ("drop_paths", "companion_paths"):
        m[k] = _strs(m.get(k, []), k)
    if m["companion_paths"] and "companion_var" not in m:
        raise InputError("companion_paths: companion_var required (no default root)")
    m.setdefault("global_rewrites", True)
    if not isinstance(m["global_rewrites"], bool):
        raise InputError("global_rewrites: bool required")
    m["replace"] = _tables(m.get("replace", []), REPLACE_KEYS, "replace")
    for t in m["replace"]:
        _regex(_str(t["pattern"], "replace.pattern"), "replace.pattern")
        if not isinstance(t["with"], str):
            raise InputError("replace.with: string required")
    m["accept"] = _tables(m.get("accept", []), ACCEPT_KEYS, "accept")
    for t in m["accept"]:
        for k in ("step", "rule", "reason"):
            _str(t[k], f"accept.{k}")
        _glob(t["path"], "accept.path")
    return m


def companion_root(m, environ=os.environ):
    var = m.get("companion_var")
    if not var:
        raise InputError("companion_var unset in manifest: no companion root")
    if not (root := environ.get(var)):
        raise InputError(f"env {var} unset: companion root unknown")
    return Path(root).expanduser()


def check_companions(m, environ=os.environ):
    if not m["companion_paths"]:
        return
    root = companion_root(m, environ)
    if missing := [p for p in m["companion_paths"] if not (root / p).exists()]:
        raise InputError(f"companion path(s) missing under {root}: {missing}")


def load_terms(path):
    """[(line_no, term)]; `#` starts a comment; zero terms -> InputError.
    A `re:<regex>` term is compiled by gate.term_rules (so a regex cannot contain `#`)."""
    try:
        lines = Path(path).read_text().splitlines()
    except OSError as e:
        raise InputError(f"denylist {path}: {e}") from None
    terms = [
        (i, t)
        for i, line in enumerate(lines, 1)
        if (t := line.split("#", 1)[0].strip())
    ]
    if not terms:
        raise InputError(f"denylist {path}: no terms")
    return terms


def required_path(value, flag, env):
    """A private input path from its flag or env fallback; neither set -> InputError (exit 2)."""
    if not value:
        raise InputError(f"{flag} PATH or env {env} required (no default)")
    return value


def load_rewrites(path):
    """[(compiled regex, replacement)]; `#` and blank lines skipped, other rows need exactly 2 TAB fields."""
    try:
        lines = Path(path).read_text().splitlines()
    except OSError as e:
        raise InputError(f"rewrites {path}: {e}") from None
    out = []
    for i, line in enumerate(lines, 1):
        if not line.strip() or line.startswith("#"):
            continue
        f = line.split("\t")
        if len(f) != 2:
            raise InputError(f"rewrites {path}:{i}: {len(f)} field(s), need 2")
        out.append((_regex(f[0], f"rewrites line {i}"), f[1]))
    return out
