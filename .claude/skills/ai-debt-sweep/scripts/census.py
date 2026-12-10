#!/usr/bin/env python3
"""ai-debt-sweep census: census.py <repo> [--stack ts|py|sh|auto] [--since <prior census.json>] [--out <path>].

Writes nothing under <repo>: every temp file lives under one tempfile.mkdtemp(). It is NOT sandboxed — it executes
target code: knip plugins load the target's own configs (vite/vitest/eslint/...) via jiti, and tsc / typescript-eslint
run the target's node_modules/typescript. Census only a repo you would run `npm test` in.
Contract: SKILL.md §2 (row shapes, keys, --since delta) and §6 (census JSON beside the plan).
"""

from __future__ import annotations

import argparse
import ast
import contextlib
import datetime as dt
import fcntl
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
from collections import Counter
from pathlib import Path

import bats_smells  # sibling modules: scripts/ is sys.path[0] when run, and the tests insert it
import cycle_breakers
import py_test_smells

SKILL = Path(__file__).resolve().parent.parent
TOOLS = SKILL / "tools"
CACHE_ROOT = Path(
    os.environ.get("AI_DEBT_SWEEP_CACHE", Path.home() / ".cache" / "ai-debt-sweep")
)
MODULE = "<module>"
ANON = "(anonymous)"
COMPLEXITY = "cognitive-complexity"
STAGE_TTL = 3600  # s: provision() deletes older `*.stage-*` dirs

# class -> tier, from references/catalog.md; GAP_CLASSES are tools-typescript.md ids the catalog lacks a row for.
TIER = {
    "misplaced-defensiveness": 2,
    "deprecated-api": 2,
    "check-weakening": 3,
    "redundant-type-assertion": 4,
    "boolean-literal-compare": 4,
    COMPLEXITY: 5,
    "long-function-file": 5,
    "speculative-generality": 5,
    "class-as-namespace": 5,
    "speculative-type-gymnastics": 5,
    "copy-paste-clones": 6,
    "unused-exports-files": 7,
    "unused-deps": 7,
    "undeclared-import": 7,
    "shadowed-variable": 8,
    "comment-saturation.ratio": 9,
    "dead-branches": 2,
    "concurrency-correctness": 2,
    "io-in-loop": 2,
    "unbounded-fetch": 2,
    "type-escape": 4,
    "unused-knobs": 5,
    "import-cycle": 5,
    "barrel-files": 5,
    "stdlib-reinvention": 6,
    "parallel-implementations": 6,
    "ui-slop": 6,
    "unnecessary-deps": 7,
    "unused-locals-params": 7,
    "dead-branches.const-flag": 7,
    "param-sprawl": 5,
    "repo-helper-reimplementation": 6,
    "hardcoded-secret": 1,
    "supabase-rls-client-secrets": 1,
    "comment-saturation.hist": 9,
    "comment-saturation.convo": 9,
    "doc-drift": 9,
    "instruction-file-rot": 9,
    "needless-indirection": 5,
    "magic-literals": 6,
    "agent-satd": 8,
    "swallowed-exception": 2,
    "hallucinated-internal-symbol": 2,
    "clock-tz-handling": 2,
    "inefficient-logic": 2,
    "test-smells": 3,
    "interaction-only-tests": 3,
    "weak-oracle": 3,
    "protected-member-access": 5,
    "layering-violation": 5,
    "debug-leftovers": 7,
    "legacy-idioms": 8,
    "overlogging": 8,
    "style-naming-drift": 8,
    "py.complexity": 8,
    "py.code-smells": 8,
    "py.unpythonic": 8,
    "py.coupling": 8,
    "comment-drift": 9,
}
GAP_CLASSES: dict[
    str, int
] = {}  # mapped classes the catalog lacks a row for; keep empty (test_delta.py pins it)
TIER.update(GAP_CLASSES)

TSE = "@typescript-eslint/"
ESLINT_CLASS = {
    TSE + "no-unnecessary-condition": "misplaced-defensiveness",
    TSE + "no-unnecessary-type-assertion": "redundant-type-assertion",
    TSE + "no-unnecessary-type-conversion": "redundant-type-assertion",
    TSE + "no-unnecessary-template-expression": "redundant-type-assertion",
    TSE + "no-unnecessary-boolean-literal-compare": "boolean-literal-compare",
    TSE + "prefer-string-starts-ends-with": "stdlib-reinvention",
    TSE + "prefer-find": "stdlib-reinvention",
    "unicorn/prefer-array-find": "stdlib-reinvention",
    "unicorn/prefer-includes": "stdlib-reinvention",
    "e18e/prefer-object-has-own": "stdlib-reinvention",
    "sonarjs/cognitive-complexity": COMPLEXITY,
    "sonarjs/no-identical-functions": "copy-paste-clones",
    "sonarjs/no-duplicated-branches": "copy-paste-clones",
    "@eslint-community/eslint-comments/require-description": "check-weakening",
    TSE + "no-shadow": "shadowed-variable",
    TSE + "no-deprecated": "deprecated-api",
    "e18e/ban-dependencies": "unnecessary-deps",
    "no-unreachable": "dead-branches",
    "no-constant-condition": "dead-branches",
    "no-constant-binary-expression": "dead-branches",
    "sonarjs/no-gratuitous-expressions": "dead-branches",
    TSE + "no-floating-promises": "concurrency-correctness",
    TSE + "no-misused-promises": "concurrency-correctness",
    "unicorn/no-static-only-class": "class-as-namespace",
    TSE + "no-extraneous-class": "class-as-namespace",
    TSE + "no-unnecessary-type-parameters": "speculative-type-gymnastics",
    TSE + "no-unnecessary-type-arguments": "speculative-type-gymnastics",
    TSE + "no-unnecessary-type-constraint": "speculative-type-gymnastics",
    TSE + "no-useless-default-assignment": "speculative-generality",
    "unicorn/no-useless-override": "speculative-generality",
}
FN_INDEX_RULE = "max-lines-per-function"
SONAR_SCORE = re.compile(r"Cognitive Complexity from (\d+) to")
COGNITIVE_T, COGNITIVE_RANKED = 15, 25  # >25 ranked, 16–25 LLM judge (C-B4a)
# share of linted files with a ruleId:null error → degraded / skipped
ESLINT_DEGRADED, ESLINT_SKIP = 0.2, 1.0
LIT = r"(?:-?\d[\d_.e+-]*n?|\"[^\"]*\"|'[^']*'|true|false|null|undefined)"
CONST_VS_CONST = re.compile(
    rf"since `{LIT} (?:[<>]=?|[!=]==?) {LIT}`"
)  # C-B1 no-unnecessary-condition exemption
FN_NAME = re.compile(r"^[^']*?'(.+)' has too many lines")
FN_LINES = re.compile(r"has too many lines \((\d+)\)")
FN_DECL = re.compile(
    r"^\s*(?:export\s+)?(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*(?::[^=]*)?=(?!=)"
)  # `const f = () =>`
JS_EXT = (".ts", ".tsx", ".mts", ".cts", ".js", ".jsx", ".mjs", ".cjs")

KNIP_CLASS = {
    "files": "unused-exports-files",
    "exports": "unused-exports-files",
    "types": "unused-exports-files",
    "nsExports": "unused-exports-files",
    "nsTypes": "unused-exports-files",
    "enumMembers": "unused-exports-files",
    "namespaceMembers": "unused-exports-files",
    "dependencies": "unused-deps",
    "devDependencies": "unused-deps",
    "unlisted": "undeclared-import",
    "duplicates": "parallel-implementations",
}
KNIP_INCLUDE = "files,exports,types,nsExports,nsTypes,enumMembers,duplicates,dependencies,devDependencies,unlisted"
KNIP_JSON_CONFIGS = ("knip.json", "knip.jsonc", ".knip.json", ".knip.jsonc")
KNIP_CODE_CONFIG = re.compile(
    r"^\.?knip(\.config)?\.[cm]?[jt]s$"
)  # unparseable here → own -c anyway (C-B3)
ROSTER_FILE = re.compile(r"unused-exports?[^/]*\.(test|spec)\.[cm]?[jt]s$")
ROSTER_ROW = re.compile(
    r"""file:\s*["']([^"']+)["']\s*,\s*(?:code|name):\s*["']([^"']+)["']"""
)
ROSTER_KINDS = {
    "exports",
    "types",
    "nsExports",
    "nsTypes",
    "enumMembers",
    "namespaceMembers",
}

SCC_LANGS = {
    "TypeScript",
    "TypeScript Typings",
    "TSX",
    "JavaScript",
    "JSX",
    "Python",
    "Shell",
    "BASH",
    "Zsh",
    "Go",
    "Rust",
    "Java",
    "Kotlin",
    "C",
    "C++",
    "C#",
    "Ruby",
    "PHP",
    "SQL",
    "CSS",
    "SCSS",
    "Lua",
    "Swift",
}
SCC_EXCLUDE_DIRS = ".git,.hg,.svn,node_modules,dist,coverage,.stryker-tmp,reports,archive,.claude,.venv,__pycache__"
TEST_PATH = re.compile(
    r"(^|/)(tests?|__tests__|__mocks__)/|\.(test|spec)\.[^/]+$|(^|/)test_[^/]+\.py$|_test\.(py|go)$|test-helpers\."
)
SCC_MIN_LINES = 40
SCC_MIN_FILES = 10
SCAN_SKIP = re.compile(
    r"(^|/)(node_modules|dist|build|coverage|\.stryker-tmp[^/]*|reports|\.claude|archive|__mocks__)/|\.d\.[cm]?ts$|\.min\.js$"
)
CSS_EXT = (".css", ".scss")


class Skip(Exception):
    """Adapter cannot run: becomes a {adapter, status: "skipped", reason} row."""


def key_of(cls: str, file: str, symbol: str | None, line: int | None = None) -> str:
    sym = symbol or MODULE
    if cls == COMPLEXITY:
        return f"{file}::{sym}@{line}"
    return f"{cls}::{file}::{sym}"


def finding(
    cls: str,
    tool: str,
    file: str,
    line: int | None,
    symbol: str | None,
    msg: str,
    count: int | None = None,
) -> dict:
    """`count` (additive) = sites one aggregate row stands for (type-escape ratchet, ui-slop histogram)."""
    sym = symbol or (ANON if cls == COMPLEXITY else MODULE)
    f = {
        "class": cls,
        "tier": TIER[cls],
        "tool": tool,
        "file": file,
        "line": line,
        "symbol": sym,
        "key": key_of(cls, file, sym, line),
        "msg": msg,
    }
    if count is not None:
        f["count"] = count
    return f


def rel(repo: Path, path: str) -> str:
    p = Path(path)
    return (
        p.resolve().relative_to(repo) if p.is_absolute() else Path(os.path.normpath(p))
    ).as_posix()


def run(
    cmd: list[str], cwd: Path, env: dict | None = None, timeout: int = 900
) -> subprocess.CompletedProcess:
    return subprocess.run(
        cmd,
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


# ---------------------------------------------------------------- provisioning (pinned tool cache)


def lock_hash() -> str:
    return hashlib.sha256((TOOLS / "package-lock.json").read_bytes()).hexdigest()[:12]


def provision() -> Path:
    cache = CACHE_ROOT / f"tools-{lock_hash()}"
    if (cache / ".ok").exists():
        return cache
    npm = shutil.which("npm")
    if not npm:
        raise Skip("npm not on PATH")
    CACHE_ROOT.mkdir(parents=True, exist_ok=True)
    for old in CACHE_ROOT.glob("*.stage-*"):  # a killed run's leftovers
        with contextlib.suppress(OSError):  # a sibling may delete it first
            if time.time() - old.stat().st_mtime > STAGE_TTL:
                shutil.rmtree(old, ignore_errors=True)
    stage = Path(tempfile.mkdtemp(prefix=f"{cache.name}.stage-", dir=CACHE_ROOT))
    for name in ("package.json", "package-lock.json"):
        shutil.copy2(TOOLS / name, stage / name)
    r = run(
        [npm, "ci", "--ignore-scripts", "--no-audit", "--no-fund"], stage, timeout=1800
    )
    if r.returncode != 0:
        shutil.rmtree(stage, ignore_errors=True)
        raise Skip(f"npm ci failed: {r.stderr.strip()[-300:]}")
    (stage / ".ok").write_text(dt.datetime.now(dt.UTC).isoformat())
    try:
        stage.rename(cache)
    except (
        OSError
    ) as e:  # a concurrent run won the rename — or a half-built dir squats `cache`
        shutil.rmtree(stage, ignore_errors=True)
        if not (cache / ".ok").exists():
            raise Skip(
                f"tools cache {cache} unverified (no .ok) after rename: {e}"
            ) from e
    return cache


def pkg_version(base: Path, name: str) -> str | None:
    try:
        return json.loads((base / "node_modules" / name / "package.json").read_text())[
            "version"
        ]
    except (OSError, ValueError, KeyError):
        return None


# ---------------------------------------------------------------- eslint


def read_lines(path: Path) -> list[str]:
    try:
        return path.read_text(errors="replace").splitlines()
    except OSError:
        return []


def fn_index(messages: list[dict], lines: list[str]) -> list[tuple]:
    """(start line, head col, end line, name|None) per function; the rule reports at the head, so end = start + N - 1."""
    out = []
    for m in messages:
        if m.get("ruleId") == FN_INDEX_RULE:
            text = m.get("message", "")
            name, n = FN_NAME.match(text), FN_LINES.search(text)
            end = m["line"] + int(n.group(1)) - 1 if n else m["line"]
            decl = (
                None
                if name or m["line"] > len(lines)
                else FN_DECL.match(lines[m["line"] - 1][: m["column"]])
            )
            out.append(
                (
                    m["line"],
                    m["column"],
                    end,
                    name.group(1) if name else decl and decl.group(1),
                )
            )
    return out


def enclosing(index: list[tuple], line: int, named: bool = True) -> tuple | None:
    inside = [r for r in index if r[0] <= line <= r[2] and (r[3] or not named)]
    return min(inside, key=lambda r: r[2] - r[0], default=None)


def complexity_fn(index: list[tuple], line: int, col: int) -> tuple | None:
    same = [
        r for r in index if r[0] == line
    ]  # sonarjs reports at the name token, the index at the function head
    if same:
        return min(same, key=lambda r: abs(r[1] - col))
    return enclosing(index, line, named=False)


def eslint_findings(repo: Path, results: list[dict], stats: Counter) -> list[dict]:
    out = []
    for f in results:
        file = rel(repo, f["filePath"])
        msgs = f.get("messages", [])
        index = fn_index(msgs, read_lines(repo / file))
        for m in msgs:
            rid = m.get("ruleId")
            if rid == FN_INDEX_RULE:
                continue
            if rid is None:
                stats["tool_errors"] += 1
                continue
            cls = ESLINT_CLASS.get(rid)
            if cls is None:
                stats["unmapped"] += 1
                continue
            text = m.get("message", "")
            if cls == "misplaced-defensiveness" and CONST_VS_CONST.search(text):
                stats["exempt_const_vs_const"] += 1
                continue
            if cls == COMPLEXITY:
                fn = complexity_fn(index, m["line"], m["column"])
                line, sym = (fn[0], fn[3] or ANON) if fn else (m["line"], ANON)
                score = SONAR_SCORE.search(text)
                if sym == "main" and file.startswith("scripts/"):
                    stats["exempt_scripts_main"] += 1
                elif score and int(score.group(1)) > COGNITIVE_T:
                    out.append(
                        complexity_finding(
                            f"eslint:{rid}", file, line, sym, int(score.group(1)), ""
                        )
                    )
                else:
                    stats["unparsed_complexity"] += 1
                continue
            fn = enclosing(index, m["line"])
            line, sym = m["line"], fn[3] if fn else MODULE
            out.append(finding(cls, f"eslint:{rid}", file, line, sym, text))
    return out


def eslint_health(results: list[dict]) -> tuple[float, str] | None:
    """(share, reason) when ≥ESLINT_DEGRADED of linted files carry a ruleId:null error (parse / not-in-project)."""
    bad = []
    for f in results:
        errs = [m for m in f.get("messages", []) if m.get("ruleId") is None]
        if errs:
            bad.append(errs[0].get("message", ""))
    if not results or len(bad) / len(results) < ESLINT_DEGRADED:
        return None
    return (
        len(bad) / len(results),
        f"eslint tool errors in {len(bad)}/{len(results)} files, e.g. {bad[0][:200]}",
    )


def raw_rule_counts(repo: Path, results: list[dict]) -> Counter:
    """(file, ruleId) -> raw violation count, before census exemptions (what ESLint compares to a suppression)."""
    return Counter(
        (rel(repo, f["filePath"]), m["ruleId"])
        for f in results
        for m in f.get("messages", [])
        if m.get("ruleId")
    )


def tag_legacy(found: list[dict], raw: Counter, supp: dict) -> int:
    """Set `legacy: true` where the repo's eslint-suppressions.json would hide the row.

    Mirrors ESLint: a (file, rule) whose violations exceed the suppressed count is reported in full, so none is legacy.
    """
    n = 0
    for f in found:
        rid = f["tool"].removeprefix("eslint:")
        cap = supp.get(f["file"], {}).get(rid, {}).get("count", 0)
        if cap and raw[(f["file"], rid)] <= cap:
            f["legacy"] = True
            n += 1
    return n


def ts_hook(repo: Path, tmp: Path) -> Path | None:
    entry = repo / "node_modules" / "typescript"
    if not (entry / "package.json").exists():
        return None
    main = json.loads((entry / "package.json").read_text()).get(
        "main", "./lib/typescript.js"
    )
    hook = tmp / "ts-redirect.cjs"
    hook.write_text(
        "const M = require('module'); const orig = M._resolveFilename;\n"
        f"const TS = {json.dumps(str((entry / main).resolve()))};\n"
        "M._resolveFilename = function (req, ...rest) { return req === 'typescript' ? TS : orig.call(this, req, ...rest); };\n"
    )
    return hook


def git_files(repo: Path, exts: tuple[str, ...]) -> list[str] | None:
    r = run(
        [
            "git",
            "-C",
            str(repo),
            "ls-files",
            "-z",
            "--cached",
            "--others",
            "--exclude-standard",
        ],
        repo,
    )
    if r.returncode != 0:
        return None
    return [
        p for p in r.stdout.split("\0") if p.endswith(exts) and (repo / p).is_file()
    ]


def adapter_eslint(ctx: dict) -> tuple[list[dict], dict]:
    repo, tmp, tools = ctx["repo"], ctx["tmp"], ctx["tools"]
    files = git_files(repo, JS_EXT)
    if files is not None and not files:
        raise Skip("no JS/TS files")
    work = tmp / "eslint"
    work.mkdir()
    (work / "node_modules").symlink_to(tools / "node_modules")
    cfg = work / "eslint.census.mjs"
    shutil.copy2(TOOLS / "eslint.census.mjs", cfg)
    supp = work / "empty-supp.json"
    supp.write_text("{}")
    out = work / "eslint.json"
    env = dict(os.environ, CENSUS_ROOT=str(repo))
    hook = ts_hook(repo, tmp)
    if hook:
        env["NODE_OPTIONS"] = f"{env.get('NODE_OPTIONS', '')} --require {hook}".strip()
    cmd = [
        str(tools / "node_modules/.bin/eslint"),
        "--no-config-lookup",
        "-c",
        str(cfg),
        "--suppressions-location",
        str(supp),
        "--no-warn-ignored",
        "-f",
        "json",
        "-o",
        str(out),
        *(files or ["."]),
    ]
    r = run(cmd, repo, env=env, timeout=1800)
    if (
        not out.exists() or not out.stat().st_size
    ):  # exit 1 = findings, exit 2 still writes JSON when it can
        raise Skip(f"eslint exit {r.returncode}: {r.stderr.strip()[-400:]}")
    stats: Counter = Counter()
    results = json.loads(out.read_text())
    health = eslint_health(results)
    if health and health[0] >= ESLINT_SKIP:
        raise Skip(health[1])
    found = eslint_findings(repo, results, stats)
    supp_path = repo / "eslint-suppressions.json"
    if supp_path.exists():
        stats["legacy"] = tag_legacy(
            found, raw_rule_counts(repo, results), json.loads(supp_path.read_text())
        )
    ts_ver = (
        pkg_version(repo, "typescript") if hook else pkg_version(tools, "typescript")
    )
    return found, {
        "exit": r.returncode,
        "files": len(files or []),
        **stats,
        **({"degraded": health[1]} if health else {}),
        "versions": {
            "eslint": pkg_version(tools, "eslint"),
            "typescript-eslint": pkg_version(tools, "typescript-eslint"),
            "eslint-plugin-sonarjs": pkg_version(tools, "eslint-plugin-sonarjs"),
            "eslint-plugin-unicorn": pkg_version(tools, "eslint-plugin-unicorn"),
            "typescript": f"{ts_ver} ({'target' if hook else 'bundled'})",
        },
    }


# ---------------------------------------------------------------- knip


def strip_jsonc(text: str) -> str:
    out, i, n, in_str = [], 0, len(text), False
    while i < n:
        c = text[i]
        if in_str:
            out.append(c)
            if c == "\\":
                out.append(text[i + 1 : i + 2])
                i += 1
            elif c == '"':
                in_str = False
        elif c == '"':
            in_str = True
            out.append(c)
        elif text.startswith("//", i):
            i = text.find("\n", i)
            i = n if i < 0 else i
            continue
        elif text.startswith("/*", i):
            i = text.find("*/", i)
            i = n if i < 0 else i + 2
            continue
        else:
            out.append(c)
        i += 1
    return re.sub(r",(\s*[}\]])", r"\1", "".join(out))


def knip_config(repo: Path, tmp: Path) -> tuple[Path, str]:
    """Always our own `-c` JSON: a repo `rules: off` (any config format) silently disables --include kinds (C-B3)."""
    code = sorted(p.name for p in repo.iterdir() if KNIP_CODE_CONFIG.match(p.name))
    for name in KNIP_JSON_CONFIGS:
        if (repo / name).exists():
            cfg = json.loads(strip_jsonc((repo / name).read_text()))
            break
    else:
        pkg = repo / "package.json"
        cfg = json.loads(pkg.read_text()).get("knip") if pkg.exists() else None
        name = "package.json#knip"
    path = tmp / "knip.census.json"
    if cfg is None:
        path.write_text("{}")
        src = f"{code[0]} not parsed → knip defaults" if code else "knip defaults"
        return path, src
    cfg.pop("rules", None)
    path.write_text(json.dumps(cfg))
    return path, f"{name} minus rules"


def roster(repo: Path) -> set[tuple[str, str]]:
    rows: set[tuple[str, str]] = set()
    for p in git_files(repo, JS_EXT) or []:
        if ROSTER_FILE.search(p):
            rows |= set(ROSTER_ROW.findall((repo / p).read_text(errors="replace")))
    return rows


def knip_findings(
    repo: Path, report: dict, rostered: set, stats: Counter
) -> list[dict]:
    out = []
    for issue in report.get("issues", []):
        file = rel(repo, issue["file"])
        for kind, cls in KNIP_CLASS.items():
            items: list = issue.get(kind) or []
            if kind == "files" and items:
                out.append(finding(cls, "knip:files", file, None, None, "unused file"))
                continue
            for it in items:
                if kind == "duplicates":  # array of arrays (C-B3 porting note)
                    names = [d["name"] for d in it]
                    out.append(
                        finding(
                            cls,
                            "knip:duplicates",
                            file,
                            it[0]["line"] if it else None,
                            "|".join(names),
                            "duplicate exports: " + ", ".join(names),
                        )
                    )
                    continue
                name = str(it["name"])
                if kind in ROSTER_KINDS and (file, name) in rostered:
                    stats["roster_subtracted"] += 1
                    continue
                out.append(
                    finding(
                        cls,
                        f"knip:{kind}",
                        file,
                        it.get("line"),
                        name,
                        f"knip {kind}: {name}",
                    )
                )
    return out


def adapter_knip(ctx: dict) -> tuple[list[dict], dict]:
    repo, tmp, tools = ctx["repo"], ctx["tmp"], ctx["tools"]
    if not (repo / "package.json").exists():
        raise Skip("no package.json")
    cfg, cfg_src = knip_config(repo, tmp)
    cmd = [
        str(tools / "node_modules/.bin/knip"),
        "--reporter",
        "json",
        "--no-exit-code",
        "--no-progress",
        "--no-config-hints",
        "--include",
        KNIP_INCLUDE,
        "-c",
        str(cfg),
    ]
    r = run(cmd, repo, timeout=900)
    try:
        report = json.loads(r.stdout)
    except ValueError as e:
        raise Skip(
            f"knip exit {r.returncode}, no JSON: {(r.stderr or r.stdout).strip()[-400:]}"
        ) from e
    stats: Counter = Counter()
    rostered = roster(repo)
    found = knip_findings(repo, report, rostered, stats)
    return found, {
        "exit": r.returncode,
        "config": cfg_src,
        "roster_rows": len(rostered),
        **stats,
        "versions": {"knip": pkg_version(tools, "knip")},
    }


# ---------------------------------------------------------------- scc


def p90(values: list[float]) -> float:
    s = sorted(values)
    return s[max(0, math.ceil(0.9 * len(s)) - 1)]


def scc_findings(repo: Path, langs: list[dict], stats: dict) -> list[dict]:
    rows = []
    for lang in langs:
        if lang.get("Name") not in SCC_LANGS:
            continue
        for f in lang.get("Files", []):
            path = rel(repo, f["Location"])
            if TEST_PATH.search(path) or f.get("Lines", 0) < SCC_MIN_LINES:
                continue
            code, comment = f.get("Code", 0), f.get("Comment", 0)
            rows.append(
                (
                    path,
                    code,
                    comment,
                    comment / (code + comment) if code + comment else 0.0,
                )
            )
    stats["files"] = len(rows)
    if len(rows) < SCC_MIN_FILES:
        stats["below_min_files"] = 1
        return []
    loc_cut, ratio_cut = p90([r[1] for r in rows]), p90([r[3] for r in rows])
    stats["p90_code"], stats["p90_ratio"] = loc_cut, round(ratio_cut, 3)
    out = []
    for path, code, comment, ratio in rows:
        if code > loc_cut:
            out.append(
                finding(
                    "long-function-file",
                    "scc",
                    path,
                    None,
                    None,
                    f"code {code} lines > repo p90 {loc_cut}",
                )
            )
        if ratio > ratio_cut:
            out.append(
                finding(
                    "comment-saturation.ratio",
                    "scc",
                    path,
                    None,
                    None,
                    f"comment ratio {ratio:.2f} > repo p90 {ratio_cut:.2f} ({comment} comment / {code} code)",
                )
            )
    return out


def adapter_scc(ctx: dict) -> tuple[list[dict], dict]:
    scc = shutil.which("scc")
    if not scc:
        raise Skip("scc not on PATH (go install github.com/boyter/scc/v4@v4.1.0)")
    r = run(
        [scc, "--by-file", "-f", "json", "--exclude-dir", SCC_EXCLUDE_DIRS, "."],
        ctx["repo"],
        timeout=600,
    )
    if r.returncode != 0:
        raise Skip(f"scc exit {r.returncode}: {r.stderr.strip()[-300:]}")
    stats: dict = {}
    found = scc_findings(ctx["repo"], json.loads(r.stdout), stats)
    ver = run([scc, "--version"], ctx["repo"]).stdout.strip().split()[-1:]
    return found, {**stats, "versions": {"scc": ver[0] if ver else None}}


# ---------------------------------------------------------------- shared TS scan scope


def scan_files(repo: Path, exts: tuple[str, ...]) -> list[str]:
    """Tracked + untracked-unignored files, minus build/archive/test paths (C-B7: no tests, no archive)."""
    return [
        p
        for p in git_files(repo, exts) or []
        if not SCAN_SKIP.search(p) and not TEST_PATH.search(p)
    ]


def chunks(xs: list[str], n: int = 400) -> list[list[str]]:
    return [xs[i : i + n] for i in range(0, len(xs), n)]


def bin_of(tools: Path, name: str) -> Path:
    b = tools / "node_modules" / ".bin" / name
    if not b.exists():
        raise Skip(f"{name} missing from the tool cache {tools}")
    return b


# ---------------------------------------------------------------- dependency-cruiser


def depcruise_findings(dc: dict, stats: Counter) -> list[dict]:
    """One import-cycle row per depcruise `import-cycle` violation, with its cycle_breakers cut in msg."""
    cuts = cycle_breakers.breakers(dc)
    out = []
    for v in dc.get("summary", {}).get("violations", []):
        name = v.get("rule", {}).get("name")
        stats[f"rule:{name}"] += 1
        if name != "import-cycle":
            continue
        members = [c["name"] for c in v.get("cycle", [])] or [v["to"]]
        scc = next((c for c in cuts if v["from"] in c["scc"]), None)
        cut = (
            "; ".join(f"{a} → {b}" for a, b in scc["cut"])
            if scc
            else "none (cycle not in the runtime graph)"
        )
        out.append(
            finding(
                "import-cycle",
                "depcruise:import-cycle",
                v["from"],
                None,
                None,
                f"runtime import cycle {v['from']} → {' → '.join(members)}; proposed cut: {cut}",
            )
        )
    return out


def importer_counts(dc: dict) -> Counter:
    return Counter(
        d["resolved"]
        for m in dc.get("modules", [])
        for d in m.get("dependencies", [])
        if not d.get("coreModule") and not d.get("couldNotResolve")
    )


def adapter_depcruise(ctx: dict) -> tuple[list[dict], dict]:
    repo, tmp, tools = ctx["repo"], ctx["tmp"], ctx["tools"]
    files = scan_files(repo, JS_EXT)
    if not files:
        raise Skip("no JS/TS files")
    roots = sorted({p.split("/", 1)[0] for p in files})
    out = tmp / "depcruise.json"
    cmd = [
        str(bin_of(tools, "depcruise")),
        *roots,
        "-c",
        str(TOOLS / "census.depcruise.cjs"),
        "-x",
        r"(^|/)archive/",
        "-T",
        "json",
        "--metrics",
        "-f",
        str(out),
    ]
    r = run(cmd, repo, timeout=900)
    if not out.exists() or not out.stat().st_size:
        raise Skip(f"depcruise exit {r.returncode}: {r.stderr.strip()[-400:]}")
    dc = json.loads(out.read_text())
    ctx["importers"] = importer_counts(dc)
    stats: Counter = Counter()
    found = depcruise_findings(dc, stats)
    summ = dc.get("summary", {})
    return found, {
        "exit": r.returncode,
        "summary_error": summ.get("error"),
        "modules": summ.get("totalCruised"),
        **stats,
        "versions": {"dependency-cruiser": pkg_version(tools, "dependency-cruiser")},
    }


# ---------------------------------------------------------------- ast-grep (bundled tools/rules)

BATCH_HEADER = re.compile(
    r"\bchunk\w*\(|\+=\s*(?:\d+|\w*(?:CHUNK|BATCH|PAGE|SIZE)\w*)\b", re.IGNORECASE
)
RETRY_HEADER = re.compile(r"attempt|tries|retr(?:y|ies)", re.IGNORECASE)
BATCH_BODY = re.compile(r"\.(?:range|in)\(")
PAGE_BODY = re.compile(r"\b(?:page|cursor|offset|nextToken)\b")


def loop_exemption(loop_text: str, py: bool = False) -> str | None:
    """C-B7 io-in-loop exemptions, read off the innermost enclosing loop (a Python header = its first line)."""
    brace = -1 if py else loop_text.find("{")
    header, body = (
        (loop_text[:brace], loop_text[brace:])
        if brace >= 0
        else (loop_text.split("\n", 1)[0], loop_text)
    )
    if BATCH_HEADER.search(header):
        return "batched-header"
    if RETRY_HEADER.search(header):
        return "retry"
    if BATCH_BODY.search(body):
        return "batched-body"
    if PAGE_BODY.search(body) and re.search(r"\bbreak\b", body):
        return "paginated"
    if re.search(r"\bcontinue\b", body) and re.search(r"\breturn\b", body):
        return "first-success"
    return None


def astgrep_findings(
    rows: list[dict], importers: Counter, stats: Counter
) -> list[dict]:
    """Rows = ast-grep --json=stream records (file already repo-relative); dispatch on ruleId."""
    out = []
    escapes: dict[str, Counter] = {}
    ctx_loops: dict[str, list[tuple[int, int, str]]] = {}
    flags: list[dict] = []
    fns: list[dict] = []
    for r in rows:
        if r["ruleId"].startswith("io-loop-ctx-"):
            b = r["range"]["byteOffset"]
            ctx_loops.setdefault(r["file"], []).append(
                (b["start"], b["end"], r["text"])
            )
    for r in rows:
        rid, file, line = r["ruleId"], r["file"], r["range"]["start"]["line"] + 1
        if rid.startswith("type-escape"):
            kind = "!" if r["text"].rstrip().endswith("!") else "as"
            escapes.setdefault(file, Counter())[kind] += 1
        elif rid.startswith("flag-call-"):
            flags.append(r)
        elif rid.startswith("fn-top-"):
            fns.append(r)
        elif rid.startswith("barrel."):
            pure = rid.startswith("barrel.pure")
            n = importers.get(file)
            out.append(
                finding(
                    "barrel-files",
                    f"astgrep:{rid}",
                    file,
                    line,
                    None,
                    (
                        "pure re-export barrel (autofix: prefer-source-imports)"
                        if pure
                        else "impure barrel: re-exports + local code or side-effect imports (judge+ask)"
                    )
                    + (f"; {n} importers" if n is not None else ""),
                )
            )
        elif rid.startswith("const-bool-flag"):
            name = r["text"].split("=", 1)[0].strip()
            out.append(
                finding(
                    "dead-branches.const-flag",
                    f"astgrep:{rid}",
                    file,
                    line,
                    name,
                    f"module-level constant flag {r['text'].strip()} — one branch arm is dead",
                )
            )
        elif rid.startswith("io-in-loop-"):
            start = r["range"]["byteOffset"]["start"]
            loops = [lp for lp in ctx_loops.get(file, []) if lp[0] <= start < lp[1]]
            loop = min(loops, key=lambda lp: lp[1] - lp[0], default=None)
            why = loop_exemption(loop[2]) if loop else None
            if why:
                stats[f"io_exempt:{why}"] += 1
                continue
            call = " ".join(r["text"].split())
            out.append(
                finding(
                    "io-in-loop",
                    f"astgrep:{rid}",
                    file,
                    line,
                    call[:60],
                    f"IO call inside a loop (N+1 candidate): {call[:120]}",
                )
            )
        elif not rid.startswith("io-loop-ctx-"):
            stats["unmapped"] += 1
    for file, c in sorted(escapes.items()):
        total = c["as"] + c["!"]
        stats["type_escapes"] += total
        out.append(
            finding(
                "type-escape",
                "astgrep:type-escape-ts",
                file,
                None,
                None,
                f"{total} type escapes ({c['as']} as, {c['!']} !) — count ratchet, never a site list",
                count=total,
            )
        )
    return out + flag_findings(flags, fns, stats) + family_findings(fns, stats)


FLAG_EXEMPT = re.compile(r"^expect\b|\.toBe\w*$")  # C-B4a: matcher callees
IDENT = re.compile(r"^[A-Za-z_$][\w$]*$")
ENTRY_NAMES = {
    "main",
    "GET",
    "POST",
    "PUT",
    "PATCH",
    "DELETE",
    "HEAD",
    "OPTIONS",
    "handler",
    "default",
    "run",
}  # C-B2 same-name families: entry points share names by contract


def fn_defs(fns: list[dict]) -> dict[str, dict[str, int]]:
    """Module-scope function name -> {file: 1-based line} from the fn-top rows."""
    defs: dict[str, dict[str, int]] = {}
    for r in fns:
        name = r["metaVariables"]["single"]["NAME"]["text"]
        defs.setdefault(name, {}).setdefault(r["file"], r["range"]["start"]["line"] + 1)
    return defs


def flag_findings(flags: list[dict], fns: list[dict], stats: Counter) -> list[dict]:
    """flag_args.py port: one param-sprawl row per mode-flag slot, aggregated by the resolved module-scope definition."""
    defs = fn_defs(fns)
    slots: dict[tuple[str, str, int], dict] = {}
    for r in flags:
        callee = r["metaVariables"]["single"]["CALLEE"]["text"]
        if FLAG_EXEMPT.search(callee):
            stats["flag_exempt:matcher"] += 1
            continue
        site, where = r["file"], defs.get(callee, {}) if IDENT.match(callee) else {}
        home = site if site in where or len(where) != 1 else next(iter(where))
        args = [
            a["text"] for a in r["metaVariables"]["multi"]["ARGS"] if a["text"] != ","
        ]
        for i, a in enumerate(args):
            if a in ("true", "false", "True", "False"):
                s = slots.setdefault(
                    (home, callee, i), {"values": Counter(), "sites": []}
                )
                s["values"][a.lower()] += 1
                s["sites"].append(f"{site}:{r['range']['start']['line'] + 1}")
    out = []
    for (home, callee, i), s in sorted(slots.items()):
        if len(s["values"]) < 2:
            stats["constant_flag_slots"] += 1
            continue
        n = sum(s["values"].values())
        out.append(
            finding(
                "param-sprawl",
                "astgrep:flag-call",
                home,
                defs.get(callee, {}).get(home),
                f"{callee}#{i}",
                f"mode flag: arg {i} of {callee} gets true×{s['values']['true']} and false×{s['values']['false']} "
                f"over {n} literal calls; sites {', '.join(s['sites'][:5])}",
                count=n,
            )
        )
    return out


def family_findings(fns: list[dict], stats: Counter) -> list[dict]:
    """C-B2 same-name module-scope families: one row per (language, name) defined in ≥2 files; entry names exempt."""
    fams: dict[tuple[str, str], dict[str, int]] = {}
    for r in fns:
        name = r["metaVariables"]["single"]["NAME"]["text"]
        if name in ENTRY_NAMES or len(name) < 3:
            stats["family_exempt"] += 1
            continue
        lang = "js" if r.get("language") == "JavaScript" else "ts"
        fams.setdefault((lang, name), {}).setdefault(
            r["file"], r["range"]["start"]["line"] + 1
        )
    out = []
    for (_lang, name), sites in sorted(fams.items()):
        if len(sites) < 2:
            continue
        files = sorted(sites)
        out.append(
            finding(
                "repo-helper-reimplementation",
                "astgrep:fn-top",
                files[0],
                sites[files[0]],
                name,
                f"`{name}` defined at module scope in {len(files)} files: "
                + ", ".join(f"{f}:{sites[f]}" for f in files[:6])
                + " (LLM judge: one helper or deliberate per-module copies?)",
                count=len(files),
            )
        )
    return out


def adapter_astgrep(ctx: dict) -> tuple[list[dict], dict]:
    repo, tools = ctx["repo"], ctx["tools"]
    files = scan_files(repo, JS_EXT)
    if not files:
        raise Skip("no JS/TS files")
    sg = bin_of(tools, "ast-grep")
    rows: list[dict] = []
    for part in chunks(files):
        r = run(
            [
                str(sg),
                "scan",
                "-c",
                str(TOOLS / "sgconfig.yml"),
                "--json=stream",
                *part,
            ],
            repo,
            timeout=600,
        )
        if r.returncode not in (0, 1):
            raise Skip(f"ast-grep exit {r.returncode}: {r.stderr.strip()[-300:]}")
        for ln in r.stdout.splitlines():
            if ln.strip():
                row = json.loads(ln)
                row["file"] = rel(repo, row["file"])
                rows.append(row)
    stats: Counter = Counter()
    found = astgrep_findings(rows, ctx.get("importers") or Counter(), stats)
    return found, {
        "files": len(files),
        **stats,
        "versions": {"@ast-grep/cli": pkg_version(tools, "@ast-grep/cli")},
    }


# ---------------------------------------------------------------- ts-morph abstraction probe (C-B4b)


def tsprobe_findings(records: list[dict], stats: Counter) -> list[dict]:
    """Only non-exempt param-never-passed ranks (93%); other kinds are judge context, counted in stats."""
    out = []
    for rec in records:
        kind, ex = rec.get("kind"), rec.get("exempt") or []
        if kind != "param-never-passed":
            stats[f"context:{kind}" + (":exempt" if ex else "")] += 1
            continue
        if ex:
            for e in ex:
                stats[f"exempt:{e}"] += 1
            continue
        probe = re.search(r"(^|/)probe-[^/]*$", rec["file"]) is not None
        out.append(
            finding(
                "unused-knobs",
                "tsprobe:param-never-passed",
                rec["file"],
                rec.get("line"),
                rec["name"],
                f"optional param never passed by any of {rec.get('evidence', {}).get('callSites', '?')} call sites "
                f"(default {rec.get('evidence', {}).get('default', '?')})"
                + ("; probe script: rank below src/" if probe else ""),
            )
        )
    return out


def adapter_tsprobe(ctx: dict) -> tuple[list[dict], dict]:
    repo, tmp, tools = ctx["repo"], ctx["tmp"], ctx["tools"]
    if not (repo / "tsconfig.json").exists():
        raise Skip("no tsconfig.json")
    work = tmp / "tsprobe"
    work.mkdir()
    (work / "node_modules").symlink_to(tools / "node_modules")
    probe = work / "ts-abstraction-probe.mjs"
    shutil.copy2(TOOLS / "ts-abstraction-probe.mjs", probe)
    r = run(["node", str(probe), str(repo)], work, timeout=1800)
    if r.returncode != 0:
        raise Skip(
            f"ts-abstraction-probe exit {r.returncode}: {r.stderr.strip()[-400:]}"
        )
    records = [json.loads(ln) for ln in r.stdout.splitlines() if ln.strip()]
    stats: Counter = Counter()
    found = tsprobe_findings(records, stats)
    return found, {
        "records": len(records),
        **stats,
        "versions": {"ts-morph": pkg_version(tools, "ts-morph")},
    }


# ---------------------------------------------------------------- tsc unused locals (flags forced on the CLI when unset)

TSC_LINE = re.compile(r"^(.+?)\((\d+),(\d+)\): error (TS\d+): (.*)$")
TSC_GLOBAL = re.compile(r"^error (TS\d+): ")
TSC_UNUSED = {"TS6133", "TS6196"}
TSC_NAME = re.compile(r"^'([^']+)'")


def tsc_findings(repo: Path, output: str, stats: Counter) -> list[dict]:
    out = []
    for ln in output.splitlines():
        m = TSC_LINE.match(ln)
        if not m:
            continue
        file, line, _col, code, text = m.groups()
        if code not in TSC_UNUSED:
            stats["other_diagnostics"] += 1
            continue
        name = TSC_NAME.match(text)
        out.append(
            finding(
                "unused-locals-params",
                f"tsc:{code}",
                rel(repo, file),
                int(line),
                name.group(1) if name else None,
                f"{code} {text}",
            )
        )
    return out


def tsc_health(r: subprocess.CompletedProcess, found: list[dict]) -> str | None:
    """Never a silent 0: config errors (global `error TS…`, TS5xxx, tsconfig-located) or an unparsed nonzero exit."""
    lines = r.stdout.splitlines()
    cfg = [
        ln
        for ln in lines
        if TSC_GLOBAL.match(ln)
        or (
            (m := TSC_LINE.match(ln))
            and (m[4].startswith("TS5") or m[1].endswith(".json"))
        )
    ]
    if cfg:
        why = f"tsc config errors ({len(cfg)}): {cfg[0][-200:]}"
        if not found:
            raise Skip(why)
        return why
    if r.returncode != 0 and not any(TSC_LINE.match(ln) for ln in lines):
        raise Skip(
            f"tsc exit {r.returncode}, no diagnostics parsed: {(r.stdout + r.stderr).strip()[-300:]}"
        )
    return None


def adapter_tsc(ctx: dict) -> tuple[list[dict], dict]:
    repo, tmp, tools = ctx["repo"], ctx["tmp"], ctx["tools"]
    if not (repo / "tsconfig.json").exists():
        raise Skip("no tsconfig.json")
    own = repo / "node_modules" / ".bin" / "tsc"
    tsc = own if own.exists() else bin_of(tools, "tsc")
    shown = run([str(tsc), "--showConfig", "-p", "tsconfig.json"], repo, timeout=120)
    if shown.returncode != 0:
        raise Skip(
            f"tsc --showConfig exit {shown.returncode}: {shown.stdout.strip()[-300:]}"
        )
    opts = json.loads(shown.stdout).get("compilerOptions", {})
    unused_flags = ("noUnusedLocals", "noUnusedParameters")
    forced = [k for k in unused_flags if not opts.get(k)]
    cmd = [str(tsc), "--noEmit", "--pretty", "false", "-p", "tsconfig.json"]
    cmd += [
        f"--{k}" for k in forced
    ]  # every TS repo gets TS6133/6196 (no-unused-vars is DROP)
    if opts.get("incremental") or opts.get("composite"):
        cmd += [
            "--tsBuildInfoFile",
            str(tmp / "census.tsbuildinfo"),
        ]  # never write the repo's buildinfo
    r = run(cmd, repo, timeout=1200)
    stats: Counter = Counter()
    found = tsc_findings(repo, r.stdout, stats)
    degraded = tsc_health(r, found)
    ver = run([str(tsc), "--version"], repo).stdout.strip().split()[-1:]
    return found, {
        **({"degraded": degraded} if degraded else {}),
        "exit": r.returncode,
        "flags": {k: bool(opts.get(k)) for k in unused_flags},
        "forced_on_cli": forced,
        **stats,
        "versions": {
            "tsc": f"{ver[0] if ver else '?'} ({'target' if tsc == own else 'bundled'})"
        },
    }


# ---------------------------------------------------------------- stylelint strict-value histogram (C-B2)

STRICT_RULE = "scale-unlimited/declaration-strict-value"
STRICT_TEXT = re.compile(r'for "(.+?)" of "(.+?)"')
CSS_TOKEN = re.compile(r"(--[\w-]+)\s*:\s*([^;}{]+)")


def css_tokens(texts: list[str]) -> dict[str, str]:
    """Raw value (lower-cased) -> first custom property declaring exactly it."""
    tokens: dict[str, str] = {}
    for t in texts:
        for name, value in CSS_TOKEN.findall(t):
            tokens.setdefault(value.strip().lower(), name)
    return tokens


def stylelint_findings(
    repo: Path, results: list[dict], tokens: dict[str, str], stats: dict
) -> list[dict]:
    """One row per (file, property) with the distinct-value histogram; one per raw value equal to a token."""
    out = []
    hist: dict[tuple[str, str], Counter] = {}
    distinct: dict[str, set[str]] = {}
    for f in results:
        file = rel(repo, f["source"])
        for w in f.get("warnings", []):
            m = (
                STRICT_TEXT.search(w.get("text", ""))
                if w.get("rule") == STRICT_RULE
                else None
            )
            if not m:
                out.append(
                    finding(
                        "ui-slop",
                        f"stylelint:{w.get('rule')}",
                        file,
                        w.get("line"),
                        w.get("rule"),
                        w.get("text", ""),
                    )
                )
                continue
            value, prop = m.groups()
            hist.setdefault((file, prop), Counter())[value] += 1
            distinct.setdefault(prop, set()).add(value)
    for (file, prop), c in sorted(hist.items()):
        n = sum(c.values())
        top = ", ".join(f"{v}×{k}" for v, k in c.most_common(8))
        out.append(
            finding(
                "ui-slop",
                f"stylelint:{STRICT_RULE}",
                file,
                None,
                prop,
                f"{n} raw {prop} values, {len(c)} distinct: {top}",
                count=n,
            )
        )
        for v, k in sorted(c.items()):
            tok = (
                tokens.get(v.lower()) if prop.endswith("color") else None
            )  # C-B2: colours only
            if tok:
                out.append(
                    finding(
                        "ui-slop",
                        f"stylelint:{STRICT_RULE}",
                        file,
                        None,
                        f"{prop}={v}",
                        f"raw {prop} {v} equals token {tok} (autofix → var({tok}))",
                        count=k,
                    )
                )
    stats["distinct"] = {p: len(v) for p, v in sorted(distinct.items())}
    stats["tokens"] = len(tokens)
    return out


def adapter_stylelint(ctx: dict) -> tuple[list[dict], dict]:
    repo, tmp, tools = ctx["repo"], ctx["tmp"], ctx["tools"]
    files = scan_files(repo, CSS_EXT)
    if not files:
        raise Skip("no CSS files")
    out = tmp / "stylelint.json"
    cmd = [
        str(bin_of(tools, "stylelint")),
        *files,
        "--config",
        str(TOOLS / "stylelint.census.mjs"),
        "--config-basedir",
        str(tools),
        "-f",
        "json",
        "-o",
        str(out),
    ]
    r = run(cmd, repo, timeout=600)
    text = out.read_text() if out.exists() and out.stat().st_size else r.stdout
    try:
        results = json.loads(text)
    except ValueError as e:
        raise Skip(f"stylelint exit {r.returncode}: {r.stderr.strip()[-300:]}") from e
    stats: dict = {}
    tokens = css_tokens([(repo / p).read_text(errors="replace") for p in files])
    found = stylelint_findings(repo, results, tokens, stats)
    return found, {
        "exit": r.returncode,
        "files": len(files),
        **stats,
        "versions": {
            "stylelint": pkg_version(tools, "stylelint"),
            "stylelint-declaration-strict-value": pkg_version(
                tools, "stylelint-declaration-strict-value"
            ),
        },
    }


# ---------------------------------------------------------------- jscpd clones (C-B2)

JSCPD_FORMATS = {
    "ts": "typescript,javascript,tsx,jsx,css",
    "py": "python",
    "sh": "bash",
}
JSCPD_IGNORE = (
    "**/*.test.*,**/*.spec.*,**/*.test-helpers.*,**/test-helpers.*,**/archive/**,**/node_modules/**,"
    "**/goldens/**,docs/**,data/**,.claude/**,**/*.config.*,vitest.*,**/dist/**,**/coverage/**,"
    "**/.stryker-tmp/**,reports/**,supabase/**,certs/**,**/.venv/**,**/venv/**,**/__pycache__/**,"
    "**/build/**,**/.tox/**,**/.mypy_cache/**,**/.ruff_cache/**,**/site-packages/**"
)
JSCPD_EXT = {"ts": (*JS_EXT, ".css", ".scss"), "py": (".py",), "sh": (".sh", ".bash")}
IMPORT_ONLY = re.compile(
    r"""^\s*(import\b.*|export\s*(\*|\{).*|[A-Za-z_$][\w$]*( as [\w$]+)?,?|\}?\s*from\s+["'].*|\}.*;?|type [\w$]+,?)\s*$"""
)  # clone_filter.py: import/export-specifier lines


def import_only(lines: list[str]) -> bool:
    body = [ln for ln in lines if ln.strip()]
    return (
        bool(body)
        and sum(bool(IMPORT_ONLY.match(ln)) for ln in body) / len(body) >= 0.8
    )


def jscpd_findings(
    repo: Path, dups: list[dict], stats: Counter, scope: set[str] | None = None
) -> list[dict]:
    """clone_filter.py port: drop same-file pairs ≤3 lines apart and import/export-only fragments.

    `scope` = the census source-file set: a pair with either side outside it (venv, build output) is dropped.
    """
    cache: dict[str, list[str]] = {}

    def frag(f: dict) -> list[str]:
        lines = cache.setdefault(f["name"], read_lines(repo / f["name"]))
        return lines[f["start"] - 1 : f["end"]]

    out = []
    for d in dups:
        a, b = d["firstFile"], d["secondFile"]
        if scope is not None and not {a["name"], b["name"]} <= scope:
            stats["out_of_scope"] += 1
            continue
        if (
            a["name"] == b["name"]
            and b["start"] <= a["end"] + 3
            and a["start"] <= b["end"] + 3
        ):
            stats["exempt_overlap"] += 1
            continue
        if import_only(frag(a)) or import_only(frag(b)):
            stats["exempt_import"] += 1
            continue
        out.append(
            finding(
                "copy-paste-clones",
                f"jscpd:{d.get('kind', 'exact')}",
                a["name"],
                a["start"],
                f"~{b['name']}",
                f"{d.get('kind', 'exact')} clone, {d.get('tokens')} tokens: {a['name']}:{a['start']}-{a['end']} "
                f"~ {b['name']}:{b['start']}-{b['end']}",
            )
        )
    return out


def adapter_jscpd(ctx: dict) -> tuple[list[dict], dict]:
    repo, tmp, tools = ctx["repo"], ctx["tmp"], ctx["tools"]
    outdir = tmp / "jscpd"
    cmd = [
        str(bin_of(tools, "jscpd")),
        ".",
        "--format",
        JSCPD_FORMATS[ctx["stack"]],
        "--min-tokens",
        "50",
        "--ignore-identifiers",
        "--similarity=0.8",
        "--kind",
        "exact,renamed,similar,gap",
        "--ignore",
        JSCPD_IGNORE,
        "-r",
        "json",
        "-o",
        str(outdir),
        "--silent",
    ]
    r = run(cmd, ctx["repo"], timeout=900)
    report = outdir / "jscpd-report.json"
    if not report.exists():
        raise Skip(
            f"jscpd exit {r.returncode}: {(r.stderr or r.stdout).strip()[-300:]}"
        )
    dups = json.loads(report.read_text()).get("duplicates", [])
    stats: Counter = Counter()
    scope = set(source_files(repo, JSCPD_EXT[ctx["stack"]]))
    if ctx["stack"] == "sh":
        scope |= set(sh_files(repo))
    found = jscpd_findings(repo, dups, stats, scope)
    return found, {
        "exit": r.returncode,
        "raw": len(dups),
        **stats,
        "versions": {"jscpd": pkg_version(tools, "jscpd")},
    }


# ---------------------------------------------------------------- gitleaks (C-B7) → security-review hand-off

SUPABASE_RULES = {"supabase-secret-key", "supabase-service-role-jwt"}
ENV_FILE = re.compile(r"(^|/)\.env[^/]*$|(^|/)\.vercel/")
ANSI = re.compile(r"\x1b\[[0-9;]*m")


def gitleaks_config(repo: Path, tmp: Path) -> tuple[Path, str]:
    own = repo / ".gitleaks.toml"
    head = (
        f"[extend]\npath = {json.dumps(str(own))}\n"
        if own.exists()
        else "[extend]\nuseDefault = true\n"
    )
    cfg = tmp / "gitleaks.census.toml"
    cfg.write_text(head + (TOOLS / "gitleaks-census.toml").read_text())
    return cfg, ("extends .gitleaks.toml" if own.exists() else "gitleaks defaults")


def gitleaks_findings(
    repo: Path, leaks: list[dict], ignored: set[str], stats: Counter
) -> list[dict]:
    """Supabase key rules → supabase-rls-client-secrets, the rest → hardcoded-secret; never copies Secret/Match."""
    out = []
    for lk in leaks:
        file, rule = rel(repo, lk["File"]), lk.get("RuleID", "?")
        cls = (
            "supabase-rls-client-secrets"
            if rule in SUPABASE_RULES
            else "hardcoded-secret"
        )
        f = finding(
            cls,
            f"gitleaks:{rule}",
            file,
            lk.get("StartLine"),
            rule,
            f"gitleaks {rule}: {lk.get('Description', '')} → hand-off to a security review",
        )
        if file in ignored and ENV_FILE.search(file):
            f["unranked"] = (
                True  # C-B7: secrets in gitignored env files are where they belong
            )
            f["msg"] += " (gitignored env file: unranked)"
            stats["unranked_gitignored_env"] += 1
        out.append(f)
    return out


def check_ignored(repo: Path, paths: list[str]) -> set[str]:
    if not paths:
        return set()
    r = subprocess.run(
        ["git", "-C", str(repo), "check-ignore", "--stdin", "-z"],
        input="\0".join(paths),
        capture_output=True,
        text=True,
        check=False,
    )
    return {p for p in r.stdout.split("\0") if p}


def adapter_gitleaks(ctx: dict) -> tuple[list[dict], dict]:
    repo, tmp = ctx["repo"], ctx["tmp"]
    gl = shutil.which("gitleaks")
    if not gl:
        raise Skip("gitleaks not on PATH (pin 8.30.1)")
    cfg, cfg_src = gitleaks_config(repo, tmp)
    r = run(
        [
            gl,
            "dir",
            ".",
            "-c",
            str(cfg),
            "--report-format",
            "json",
            "--report-path",
            "-",
            "--no-banner",
            "--redact=100",
            "--log-level",
            "error",
        ],
        repo,
        timeout=900,
    )
    err = ANSI.sub("", r.stderr).strip()[-300:]
    # config error = FTL on stderr, exit 1, empty report (never a silent 0)
    if not r.stdout.strip():
        raise Skip(f"gitleaks exit {r.returncode}, no report: {err}")
    try:
        leaks = json.loads(r.stdout)
    except ValueError as e:
        raise Skip(f"gitleaks exit {r.returncode}: {err}") from e
    stats: Counter = Counter()
    ignored = check_ignored(repo, sorted({rel(repo, lk["File"]) for lk in leaks}))
    found = gitleaks_findings(repo, leaks, ignored, stats)
    ver = run([gl, "version"], repo).stdout.strip()
    return found, {
        "exit": r.returncode,
        "config": cfg_src,
        "dist": "present" if (repo / "dist").is_dir() else "absent",
        **stats,
        "versions": {"gitleaks": ver or None},
    }


# ---------------------------------------------------------------- agnix instruction-file rot (C-B6)

AGNIX_ROT = re.compile(r"^(REF-|XP-|CC-MEM-0(01|04|11)$)")
AGNIX_SKILL_QUALITY = re.compile(r"^(AS-|CC-SK-|XP-SK-)")
AGNIX_VERSION_REF = re.compile(
    r"not found: @[\d.]+$"
)  # `pkg`@1.2.3 pins parsed as @imports
SKILL_DIR = re.compile(r"^(.*?(?:^|/)skills/[^/]+)/")
VENDOR_KEY = re.compile(r"^(version|license|author):", re.MULTILINE)


def vendored_skill(repo: Path, skill_dir: str) -> bool:
    """A skill dir is vendored when it is a symlink, ships a LICENSE, or its frontmatter carries version/license/author."""
    d = repo / skill_dir
    if d.is_symlink() or any(d.glob("LICENSE*")):
        return True
    head = "\n".join(read_lines(d / "SKILL.md")[:15])
    return bool(VENDOR_KEY.search(head))


def agnix_findings(repo: Path, diags: list[dict], stats: Counter) -> list[dict]:
    out = []
    for dg in diags:
        rule, file = dg.get("rule", ""), dg.get("file", "")
        if AGNIX_SKILL_QUALITY.match(rule) or not AGNIX_ROT.match(rule):
            bucket = "skill_quality" if AGNIX_SKILL_QUALITY.match(rule) else "other"
            stats[f"{bucket}:{rule}"] += 1
            continue
        if AGNIX_VERSION_REF.search(dg.get("message", "")):
            stats["exempt_version_ref"] += 1
            continue
        sk = SKILL_DIR.match(file)
        if sk and vendored_skill(repo, sk.group(1)):
            stats["vendored_skill"] += 1
            continue
        out.append(
            finding(
                "instruction-file-rot",
                f"agnix:{rule}",
                file,
                dg.get("line"),
                rule,
                f"agnix {rule}: {dg.get('message', '')}",
            )
        )
    return out


def agnix_bin(tools: Path) -> Path:
    """`npm ci --ignore-scripts` skips agnix's postinstall: run it once in the cache (checksum-verified download)."""
    pkg = tools / "node_modules" / "agnix"
    native = pkg / "bin" / "agnix-binary"
    if not native.exists():
        r = run(["node", "install.js"], pkg, timeout=300)
        if r.returncode != 0 or not native.exists():
            raise Skip(
                f"agnix postinstall failed (exit {r.returncode}): {(r.stderr or r.stdout).strip()[-300:]}"
            )
    return native


def adapter_agnix(ctx: dict) -> tuple[list[dict], dict]:
    repo, tools = ctx["repo"], ctx["tools"]
    r = run([str(agnix_bin(tools)), "--format", "json", "."], repo, timeout=300)
    try:
        report = json.loads(r.stdout)
    except ValueError as e:
        raise Skip(f"agnix exit {r.returncode}: {r.stderr.strip()[-300:]}") from e
    stats: Counter = Counter()
    found = agnix_findings(repo, report.get("diagnostics", []), stats)
    return found, {
        "exit": r.returncode,
        "files_checked": report.get("files_checked"),
        **stats,
        "versions": {"agnix": report.get("version")},
    }


# ---------------------------------------------------------------- comment probes hist / convo (C-B6)

COMMENT_EXT = (*JS_EXT, ".py", ".sh", ".bash")
COMMENT_SKIP = re.compile(r"^docs/|(^|/)fixtures?/")  # seeded probe fixtures, not debt
COMMENT_CLASS = {
    "hist-comment-": "comment-saturation.hist",
    "convo-comment-": "comment-saturation.convo",
}


def comment_findings(rows: list[dict], stats: Counter) -> list[dict]:
    """hist = per-site judge row (ruling provenance is kept on purpose); convo = `block: true` (pre-commit block)."""
    out = []
    for r in rows:
        cls = next(
            (c for p, c in COMMENT_CLASS.items() if r["ruleId"].startswith(p)), None
        )
        if cls is None:
            stats["unmapped"] += 1
            continue
        text = " ".join(r["text"].split())
        f = finding(
            cls,
            f"comments:{r['ruleId']}",
            r["file"],
            r["range"]["start"]["line"] + 1,
            None,
            f"{cls.split('.')[-1]} comment: {text[:160]}",
        )
        if cls.endswith(".convo"):
            f["block"] = True
        out.append(f)
    return out


def adapter_comments(ctx: dict) -> tuple[list[dict], dict]:
    repo, tools = ctx["repo"], ctx["tools"]
    files = [
        p
        for p in git_files(repo, COMMENT_EXT) or []
        if not SCAN_SKIP.search(p) and not COMMENT_SKIP.search(p)
    ]  # tests included: C-B6 hist hits sat in tests 12 of 16
    if not files:
        raise Skip("no source files")
    sg = bin_of(tools, "ast-grep")
    rows: list[dict] = []
    for part in chunks(files):
        r = run(
            [
                str(sg),
                "scan",
                "-c",
                str(TOOLS / "comment-sgconfig.yml"),
                "--json=stream",
                *part,
            ],
            repo,
            timeout=600,
        )
        if r.returncode not in (0, 1):
            raise Skip(f"ast-grep exit {r.returncode}: {r.stderr.strip()[-300:]}")
        for ln in r.stdout.splitlines():
            if ln.strip():
                row = json.loads(ln)
                row["file"] = rel(repo, row["file"])
                rows.append(row)
    stats: Counter = Counter()
    found = comment_findings(rows, stats)
    return found, {
        "files": len(files),
        **stats,
        "versions": {"@ast-grep/cli": pkg_version(tools, "@ast-grep/cli")},
    }


# ---------------------------------------------------------------- cite_probe git-deleted tier (C-B6)

CODE_SPAN = re.compile(r"`([^`\n]+)`")
MD_LINK = re.compile(r"\[[^\]\n]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
PATHLIKE = re.compile(
    r"^(\.{1,2}/|~/)?[\w.@+-]+(/[\w.@+-]+)+/?$"
    r"|^[\w.@+-]+\.(md|py|ts|tsx|js|mjs|cjs|sh|bash|json|ya?ml|toml|bats|txt|cfg|ini)$"
)
CITE_SKIP_CHARS = set("*<>{}$|?[] =,;()'\"")
HAS_EXT = re.compile(r"\.[A-Za-z0-9]{1,6}$")
HOST = re.compile(r"^[\w-]+(\.[\w-]+)*\.[a-z]{2,}$", re.IGNORECASE)
NPM_RUN = re.compile(r"\b(?:npm|pnpm|bun) run(?:\s+-\S+)*\s+([\w:.-]+)")
CITE_NEGATION = re.compile(r"(?i)\b(deleted|formerly|retired|was|removed)\b|\bex-")
CITE_EXCLUDE = re.compile(
    r"(^|/)archive/|(^|/)node_modules/|(^|/)research(_results)?/|(^|/)\d{4}-\d{2}-\d{2}-[^/]*research[^/]*\.md$"
)
AUTO_MEMORY = {"project_state.md", "MEMORY.md", "roadmap.md"}
PKG_KEY = re.compile(r'^-\s*"([^"]+)"\s*:', re.MULTILINE)


def deleted_paths(repo: Path) -> set[str]:
    """Every path git history deleted or renamed away (`git log --diff-filter=DR --name-status`)."""
    r = run(
        [
            "git",
            "-C",
            str(repo),
            "log",
            "--diff-filter=DR",
            "--name-status",
            "--format=",
        ],
        repo,
        timeout=300,
    )
    out = set()
    for ln in r.stdout.splitlines():
        parts = ln.split("\t")
        if len(parts) >= 2 and parts[0][:1] in ("D", "R"):
            out.add(parts[1])
    return out


def cite_noise(t: str, tracked_top: set[str]) -> bool:
    """C-B6 parser fixes: `~`/memory paths, bare `.ext`, host.tld/…, slash-words outside any tracked root."""
    if t.startswith(("~", "/")) or re.match(r"^(\./)?memory/", t):
        return True
    if t in AUTO_MEMORY:  # bare auto-memory basename: never suffix-match a deleted path
        return True
    if t.startswith(".") and "/" not in t:
        return True
    first = t.removeprefix("./").split("/", 1)[0]
    return (
        "/" in t
        and not t.startswith("../")
        and first not in tracked_top
        and bool(HOST.match(first) or not HAS_EXT.search(t.rstrip("/")))
    )


def cite_findings(
    md_texts: dict[str, str],
    tracked: set[str],
    deleted: set[str],
    scripts: dict[str, tuple[set, set]],
    stats: Counter,
) -> list[tuple[str, int, str, str, str | None]]:
    """(md, line, cite, why) for cites that are missing now AND that git history deleted; negated lines dropped."""
    dirs = {str(Path(p).parent) for p in tracked}
    while any(str(Path(d).parent) not in dirs for d in dirs if d != "."):
        dirs |= {str(Path(d).parent) for d in dirs}
    top = {p.split("/", 1)[0] for p in tracked}
    bases = {Path(p).name for p in tracked}
    out = []

    def exists(p: str) -> bool:
        p = os.path.normpath(p).rstrip("/")
        return p in tracked or p in dirs

    for md, text in sorted(md_texts.items()):
        md_dir, fence = os.path.dirname(md), False
        for n, line in enumerate(text.splitlines(), 1):
            if line.lstrip().startswith(("```", "~~~")):
                fence = not fence
                continue
            if fence:
                continue
            cands = [("link", t) for t in MD_LINK.findall(line)] + [
                ("path", t) for t in CODE_SPAN.findall(line)
            ]
            for kind, raw in cands:
                t = raw.strip()
                if kind == "link":
                    if re.match(r"^[a-z][a-z0-9+.-]*:", t) or t.startswith("#"):
                        continue
                    t = t.split("#", 1)[0]
                elif (
                    not PATHLIKE.match(t)
                    or CITE_SKIP_CHARS & set(t)
                    or re.match(r"^(@[\w-]+/|\d+/)", t)
                ):
                    continue
                if not t or cite_noise(t, top):
                    continue
                paths = [os.path.normpath(os.path.join(md_dir, t)), os.path.normpath(t)]
                if any(exists(p) for p in paths) or (
                    "/" not in t and Path(t).name in bases
                ):
                    continue
                hit = next((p for p in paths if p in deleted), None)
                tail = "/" + re.sub(r"^(\.\.?/)+", "", t).rstrip("/")
                if hit is None and not any(d.endswith(tail) for d in deleted):
                    stats["missing_not_deleted"] += 1
                    continue
                if CITE_NEGATION.search(line):
                    stats["exempt_negation"] += 1
                    continue
                out.append((md, n, raw, "path deleted in git history", hit or paths[1]))
            for m in NPM_RUN.finditer(" ".join(CODE_SPAN.findall(line))):
                s, pj = m.group(1), nearest_pkg(md_dir, scripts)
                if pj is None or s in scripts[pj][0] or s not in scripts[pj][1]:
                    continue
                if CITE_NEGATION.search(line):
                    stats["exempt_negation"] += 1
                    continue
                out.append(
                    (md, n, m.group(0), f"npm script `{s}` removed from {pj}", None)
                )
    return out


def nearest_pkg(md_dir: str, scripts: dict) -> str | None:
    d = md_dir
    while True:
        k = f"{d}/package.json" if d else "package.json"
        if k in scripts:
            return k
        if not d:
            return None
        d = os.path.dirname(d)


def script_sets(repo: Path, tracked: set[str]) -> dict[str, tuple[set, set]]:
    """package.json → (current script names, keys some past commit removed from it)."""
    out = {}
    for pj in sorted(p for p in tracked if Path(p).name == "package.json"):
        if CITE_EXCLUDE.search(pj):
            continue
        try:
            now = set(json.loads((repo / pj).read_text()).get("scripts", {}))
        except (OSError, ValueError):
            continue
        log = run(["git", "-C", str(repo), "log", "-p", "--format=", "--", pj], repo)
        out[pj] = (now, set(PKG_KEY.findall(log.stdout)))
    return out


def adapter_cite(ctx: dict) -> tuple[list[dict], dict]:
    repo = ctx["repo"]
    files = git_files(repo, (".md",))
    if files is None:
        raise Skip("not a git work tree")
    tracked = set(git_files(repo, ("",)) or [])
    mds = {}
    for p in files:
        sk = SKILL_DIR.match(p)
        if CITE_EXCLUDE.search(p) or (sk and vendored_skill(repo, sk.group(1))):
            continue
        mds[p] = (repo / p).read_text(errors="replace")
    stats: Counter = Counter()
    rows = cite_findings(
        mds, tracked, deleted_paths(repo), script_sets(repo, tracked), stats
    )
    ignored = check_ignored(repo, sorted({p for *_, p in rows if p}))
    found = []
    for md, n, cite, why, path in rows:
        if path in ignored:
            stats["exempt_gitignored"] += 1
            continue
        found.append(
            finding(
                "doc-drift",
                "cite",
                md,
                n,
                cite,
                f"cite `{cite}` no longer resolves: {why}",
            )
        )
    return found, {"md_files": len(mds), **stats, "versions": {}}


# ---------------------------------------------------------------- shell + Python file sets (tools-shell.md, tools-python.md)

LANG_SKIP = re.compile(r"^docs/|(^|/)fixtures?/")  # seeded probe fixtures, not debt
SH_EXT = (".sh", ".bash")
SH_SHEBANG = re.compile(rb"^#![^\n]*\b(?:ba)?sh\b")
UVX_TIMEOUT = 1200


def source_files(repo: Path, exts: tuple[str, ...]) -> list[str]:
    """Tracked + untracked-unignored files minus build/archive/fixture paths and vendored skills."""
    vendored: dict[str, bool] = {}
    out = []
    for p in git_files(repo, exts) or []:
        if SCAN_SKIP.search(p) or LANG_SKIP.search(p):
            continue
        sk = SKILL_DIR.match(p)
        if sk and vendored.setdefault(sk.group(1), vendored_skill(repo, sk.group(1))):
            continue
        out.append(p)
    return out


def sh_files(repo: Path) -> list[str]:
    """`*.sh`, `*.bash`, and extensionless files with a sh/bash shebang."""
    out = []
    for p in source_files(repo, ("",)):
        if p.endswith(SH_EXT):
            out.append(p)
        elif "." not in Path(p).name:
            try:
                with (repo / p).open("rb") as fh:
                    head = fh.read(128)
            except OSError:
                continue
            if SH_SHEBANG.match(head):
                out.append(p)
    return out


def uvx() -> str:
    u = shutil.which("uvx")
    if not u:
        raise Skip("uvx not on PATH")
    return u


# ---------------------------------------------------------------- shellcheck (C-B1, C-B2, C-B6, B5)

SC_INCLUDE = "SC2312,SC2006,SC2003,SC2002,SC2000,SC2154"
SC_BATS = "SC2314,SC2315"
SC_CLASS = {
    "SC2312": "swallowed-exception",
    "SC2006": "legacy-idioms",
    "SC2003": "legacy-idioms",
    "SC2002": "stdlib-reinvention",
    "SC2000": "stdlib-reinvention",
    "SC2154": "hallucinated-internal-symbol",
    "SC2314": "test-smells",
    "SC2315": "test-smells",
}
SC_LOG_CMD = re.compile(
    r"^\s*(?:echo|printf|log\w*|info|warn\w*|err\w*|die|debug|msg)\b"
)
SC_DECISION = re.compile(
    r"\[\[?\s|<\s*<\(|^\s*(?:(?:local|export|declare|readonly|typeset)\s+(?:-\w+\s+)*)?[A-Za-z_]\w*(?:\[[^]]*\])?\+?="
)
SC_VAR = re.compile(r"^(\S+) is referenced but not assigned")


def shellcheck_findings(repo: Path, comments: list[dict], stats: Counter) -> list[dict]:
    """SC2312 kept only in decision context (test, assignment, `< <(…)`), never in echo/log/printf args (C-B1)."""
    out, cache = [], {}
    for c in comments:
        code = f"SC{c['code']}"
        cls = SC_CLASS.get(code)
        if cls is None:
            stats["unmapped"] += 1
            continue
        file = rel(repo, c["file"])
        if code == "SC2312":
            lines = cache.setdefault(file, read_lines(repo / file))
            text = lines[c["line"] - 1] if c["line"] <= len(lines) else ""
            if SC_LOG_CMD.match(text) or not SC_DECISION.search(text):
                stats["exempt_sc2312_context"] += 1
                continue
        var = SC_VAR.match(c["message"])
        out.append(
            finding(
                cls,
                f"shellcheck:{code}",
                file,
                c["line"],
                var.group(1) if var else None,
                f"{code}: {c['message']}",
            )
        )
    return out


def adapter_shellcheck(ctx: dict) -> tuple[list[dict], dict]:
    repo = ctx["repo"]
    sc = shutil.which("shellcheck")
    if not sc:
        raise Skip("shellcheck not on PATH")
    files, bats = sh_files(repo), source_files(repo, (".bats",))
    if not files and not bats:
        raise Skip("no shell or bats files")
    comments: list[dict] = []
    passes = [
        (f, ["-o", "check-extra-masked-returns", "-i", SC_INCLUDE])
        for f in chunks(files)
    ]
    passes += [(f, ["-i", SC_BATS]) for f in chunks(bats)]
    for part, opts in passes:
        r = run([sc, "-f", "json1", *opts, *part], repo, timeout=600)
        if r.returncode not in (0, 1):
            raise Skip(f"shellcheck exit {r.returncode}: {r.stderr.strip()[-300:]}")
        comments += json.loads(r.stdout or "{}").get("comments", [])
    stats: Counter = Counter()
    found = shellcheck_findings(repo, comments, stats)
    ver = re.search(r"version: (\S+)", run([sc, "--version"], repo).stdout)
    return found, {
        "files": len(files),
        "bats_files": len(bats),
        **stats,
        "versions": {"shellcheck": ver.group(1) if ver else None},
    }


# ---------------------------------------------------------------- complexity bands + shell fn metrics (C-B4a)

SH_METRICS = ["--with", "tree-sitter==0.26.0", "--with", "tree-sitter-bash==0.25.1"]


def complexity_finding(
    tool: str, file: str, line: int | None, fn: str, score: int, extra: str
) -> dict:
    band = "ranked" if score > COGNITIVE_RANKED else "LLM judge"
    f = finding(
        COMPLEXITY,
        tool,
        file,
        line,
        fn,
        f"cognitive {score} > {COGNITIVE_T} ({band}){extra}",
    )
    if score <= COGNITIVE_RANKED:
        f["judge"] = True
    return f


def sh_metric_findings(recs: list[dict], stats: Counter) -> list[dict]:
    """One row per function or per-file `<main>` record over T=15; watermark key `file::fn@line`."""
    out = []
    for r in recs:
        stats["mains" if r["fn"] == "<main>" else "functions"] += 1
        if r["cognitive"] <= COGNITIVE_T:
            continue
        out.append(
            complexity_finding(
                "sh_fn_metrics",
                r["file"],
                r["line"],
                r["fn"],
                r["cognitive"],
                f"; loc {r['loc']}, nesting {r['max_nesting']}, ccn {r['ccn']}",
            )
        )
    return out


def adapter_sh_fn_metrics(ctx: dict) -> tuple[list[dict], dict]:
    repo = ctx["repo"]
    files = sh_files(repo)
    if not files:
        raise Skip("no shell files")
    u = uvx()
    recs: list[dict] = []
    for part in chunks(files):
        r = run(
            [
                u,
                "-q",
                *SH_METRICS,
                "python",
                "-I",
                str(Path(__file__).parent / "sh_fn_metrics.py"),
                *part,
            ],
            repo,
            timeout=UVX_TIMEOUT,
        )
        if r.returncode != 0:
            raise Skip(f"sh_fn_metrics exit {r.returncode}: {r.stderr.strip()[-300:]}")
        recs += json.loads(r.stdout)
    stats: Counter = Counter()
    found = sh_metric_findings(recs, stats)
    return found, {
        "files": len(files),
        **stats,
        "versions": {"tree-sitter": "0.26.0", "tree-sitter-bash": "0.25.1"},
    }


# ---------------------------------------------------------------- bats smells v2 (B5) + shfmt (B6)


def bats_findings(repo: Path, hits: list[dict]) -> list[dict]:
    return [
        finding(
            "test-smells",
            f"bats_smells:{h['probe']}",
            rel(repo, h["file"]),
            h["line"],
            h["test"],
            f'bats test {h["probe"]}: @test "{h["test"]}"',
        )
        for h in hits
    ]


def adapter_bats_smells(ctx: dict) -> tuple[list[dict], dict]:
    repo = ctx["repo"]
    files = source_files(repo, (".bats",))
    if not files:
        raise Skip("no bats files")
    hits = [h for p in files for h in bats_smells.scan(repo / p)]
    return bats_findings(repo, hits), {"files": len(files), "versions": {}}


SHFMT_KEYS = re.compile(
    r"^\s*(shell_variant|binary_next_line|switch_case_indent|space_redirects|keep_padding|function_next_line)\s*=",
    re.MULTILINE,
)
SHFMT_SECTION = re.compile(r"^\s*\[(\*|[^\]]*\b(?:sh|bash)\b[^\]]*)\]", re.MULTILINE)


def shfmt_config(repo: Path) -> bool:
    """shfmt runs only under the repo's own formatter config: an .editorconfig shell section or shfmt keys."""
    try:
        text = (repo / ".editorconfig").read_text(errors="replace")
    except OSError:
        return False
    return bool(SHFMT_KEYS.search(text) or SHFMT_SECTION.search(text))


def adapter_shfmt(ctx: dict) -> tuple[list[dict], dict]:
    repo = ctx["repo"]
    files = sh_files(repo)
    if not files:
        raise Skip("no shell files")
    if not shfmt_config(repo):
        raise Skip("no .editorconfig formatter config: style classes skipped (C-B6)")
    u = uvx()
    unformatted: list[str] = []
    for part in chunks(files):
        r = run(
            [u, "-q", "--from", "shfmt-py==4.2.0", "shfmt", "-l", *part],
            repo,
            timeout=UVX_TIMEOUT,
        )
        if r.returncode not in (0, 1):
            raise Skip(f"shfmt exit {r.returncode}: {r.stderr.strip()[-300:]}")
        unformatted += [ln.strip() for ln in r.stdout.splitlines() if ln.strip()]
    found = [
        finding(
            "style-naming-drift",
            "shfmt",
            rel(repo, p),
            None,
            None,
            "not shfmt-formatted under the repo's .editorconfig",
        )
        for p in unformatted
    ]
    return found, {"files": len(files), "versions": {"shfmt-py": "4.2.0"}}


# ---------------------------------------------------------------- ruff (B1–B7, tools-python.md)

RUFF = "ruff@0.17.4"
RUFF_CLASS = {
    **dict.fromkeys(
        ("S110", "S112", "BLE001", "E722", "TRY203"), "swallowed-exception"
    ),
    **dict.fromkeys(("F821", "F811", "F822", "F823"), "hallucinated-internal-symbol"),
    **dict.fromkeys(("ASYNC2", "RUF006"), "concurrency-correctness"),
    "DTZ": "clock-tz-handling",
    **dict.fromkeys(("F401", "F841", "ARG", "RUF059", "B007"), "unused-locals-params"),
    **dict.fromkeys(("T100", "T203", "ERA001"), "debug-leftovers"),
    **dict.fromkeys(("FURB", "SIM110"), "stdlib-reinvention"),
    **dict.fromkeys(("PERF401", "SIM115", "C4", "PIE"), "inefficient-logic"),
    "PLR2004": "magic-literals",
    **dict.fromkeys(("A", "PLW2901", "PLR1704"), "shadowed-variable"),
    "UP": "legacy-idioms",
    **dict.fromkeys(("UP005", "UP017", "UP019", "UP026", "UP035"), "deprecated-api"),
    **dict.fromkeys(("G", "LOG"), "overlogging"),
    **dict.fromkeys(("FIX", "TD"), "agent-satd"),
    **dict.fromkeys(
        ("DOC202", "DOC403", "DOC502"), "comment-drift"
    ),  # extraneous only; missing-section ≠ drift
    "SLF001": "protected-member-access",
    "PT": "test-smells",
    **dict.fromkeys(("PGH004", "RUF100"), "check-weakening"),
}
RUFF_COUNT_CLASSES = {
    "overlogging",
    "agent-satd",
}  # ratchet / density: one counted row per file
RUFF_JUDGE_CLASSES = {"magic-literals"}  # LLM-judge hint list, as TS (C-B2)
RUFF_CCN = re.compile(r"^`(.+?)` is too complex \((\d+) > 0\)")
NOQA = re.compile(r"#\s*noqa(?::\s*([\w, ]+))?", re.IGNORECASE)


def ruff_class(code: str) -> str | None:
    """Longest select prefix wins (`UP035` before `UP`), never across a family (`A` ≠ `ANN401`)."""
    fam = code.rstrip("0123456789")
    for k in sorted(RUFF_CLASS, key=len, reverse=True):
        if code.startswith(k) and k.rstrip("0123456789") == fam:
            return RUFF_CLASS[k]
    return None


def noqa_silenced(lines: list[str], row: int | None, code: str) -> bool:
    m = NOQA.search(lines[row - 1]) if row and row <= len(lines) else None
    return bool(m) and (
        m.group(1) is None or code in m.group(1).replace(" ", "").split(",")
    )


def ruff_findings(
    repo: Path, diags: list[dict], stats: Counter
) -> tuple[list[dict], dict[tuple[str, int], int]]:
    """Per-site rows, counted rows for ratchet/density classes, and a `(file, def line) → ccn` column (C901)."""
    out, ccn, counted, cache = [], {}, Counter(), {}
    for d in diags:
        file, code = rel(repo, d["filename"]), d.get("code") or ""
        line = d["location"]["row"]
        if code == "C901":
            m = RUFF_CCN.match(d["message"])
            if m:
                ccn[(file, line)] = int(m.group(2))
            continue
        cls = ruff_class(code)
        if cls is None:
            stats["unmapped"] += 1
            continue
        if cls in RUFF_COUNT_CLASSES:
            counted[(cls, file)] += 1
            continue
        f = finding(cls, f"ruff:{code}", file, line, None, f"{code}: {d['message']}")
        if noqa_silenced(
            cache.setdefault(file, read_lines(repo / file)), d.get("noqa_row"), code
        ):
            f["silenced"] = True
            stats["silenced_noqa"] += 1
        if cls in RUFF_JUDGE_CLASSES:
            f["judge"] = True
        out.append(f)
    for (cls, file), n in sorted(counted.items()):
        out.append(
            finding(
                cls,
                "ruff:count",
                file,
                None,
                None,
                f"{n} {cls} sites (count only, never a site list)",
                count=n,
            )
        )
    return out, ccn


def ruff_select() -> str:
    return ",".join([*RUFF_CLASS, "C901"])


def adapter_ruff(ctx: dict) -> tuple[list[dict], dict]:
    repo = ctx["repo"]
    files = source_files(repo, (".py",))
    if not files:
        raise Skip("no Python files")
    u = uvx()
    diags: list[dict] = []
    for part in chunks(files):
        r = run(
            [
                u,
                "-q",
                RUFF,
                "check",
                "--isolated",
                "--ignore-noqa",
                "--preview",
                "--output-format",
                "json",
                "--no-cache",
                "--exit-zero",
                "--select",
                ruff_select(),
                "--config",
                "lint.mccabe.max-complexity=0",
                *part,
            ],
            repo,
            timeout=UVX_TIMEOUT,
        )
        if r.returncode != 0:
            raise Skip(f"ruff exit {r.returncode}: {r.stderr.strip()[-300:]}")
        diags += json.loads(r.stdout or "[]")
    stats: Counter = Counter()
    found, ccn = ruff_findings(repo, diags, stats)
    ctx["py_ccn"] = ccn
    return found, {
        "files": len(files),
        **stats,
        "versions": {"ruff": RUFF.split("@")[1]},
    }


# ---------------------------------------------------------------- complexipy cognitive + watermark key (B4a)

COMPLEXIPY = "complexipy==8.3.0"


def py_def_lines(source: str) -> dict[str, list[int]]:
    """`Class::method` / `fn` → def lines in source order (complexipy JSON carries no lines)."""
    out: dict[str, list[int]] = {}

    def walk(node, prefix: str):
        for n in ast.iter_child_nodes(node):
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                out.setdefault(prefix + n.name, []).append(n.lineno)
                walk(n, prefix)
            elif isinstance(n, ast.ClassDef):
                walk(n, f"{prefix}{n.name}::")
            else:
                walk(n, prefix)

    try:
        walk(ast.parse(source), "")
    except (SyntaxError, ValueError):
        return {}
    for v in out.values():
        v.sort()
    return out


def complexipy_findings(
    repo: Path, rows: list[dict], ccn: dict, stats: Counter
) -> list[dict]:
    out, lines_of, seen = [], {}, Counter()
    for r in rows:
        file, fn, score = r["path"], r["function_name"], r["complexity"]
        if score <= COGNITIVE_T:
            continue
        defs = lines_of.setdefault(
            file, py_def_lines((repo / file).read_text(errors="replace"))
        )
        cands = defs.get(fn, [])
        line = cands[seen[(file, fn)]] if seen[(file, fn)] < len(cands) else None
        seen[(file, fn)] += 1
        if line is None:
            stats["unjoined_line"] += 1
        c = ccn.get((file, line))
        out.append(
            complexity_finding(
                "complexipy",
                file,
                line,
                fn,
                score,
                f"; ccn {c}" if c is not None else "",
            )
        )
    return out


def adapter_complexipy(ctx: dict) -> tuple[list[dict], dict]:
    repo, tmp = ctx["repo"], ctx["tmp"]
    files = source_files(repo, (".py",))
    if not files:
        raise Skip("no Python files")
    u = uvx()
    rows: list[dict] = []
    for i, part in enumerate(chunks(files)):
        out = tmp / f"cpx-{i}.json"
        r = run(
            [
                u,
                "-q",
                COMPLEXIPY,
                *part,
                "-C",
                "no",
                "-q",
                "-i",
                "--cache-dir",
                str(tmp / "cpx-cache"),
                "--output-format",
                "json",
                "--output",
                str(out),
            ],
            repo,
            timeout=UVX_TIMEOUT,
        )
        if r.returncode != 0 or not out.exists():
            raise Skip(f"complexipy exit {r.returncode}: {r.stderr.strip()[-300:]}")
        rows += json.loads(out.read_text())
    stats: Counter = Counter()
    found = complexipy_findings(repo, rows, ctx.get("py_ccn") or {}, stats)
    return found, {
        "files": len(files),
        "functions": len(rows),
        **stats,
        "versions": {"complexipy": COMPLEXIPY.split("==")[1]},
    }


# ---------------------------------------------------------------- python-simplifier analyzers: LLM-judge feed

SIMPLIFIER = Path(
    os.environ.get(
        "AI_DEBT_SWEEP_SIMPLIFIER",
        Path.home() / ".claude" / "skills" / "python-simplifier" / "scripts",
    )
)
SIMPLIFIER_RUNS = {
    "complexity": ["analyze_complexity.py"],
    "overengineering": ["find_overengineering.py"],
    "dead_code": ["find_dead_code.py", "--min-confidence", "80"],
    "duplicates": ["find_duplicates.py", "--min-lines", "5"],
    "unpythonic": ["find_unpythonic.py"],
    "code_smells": ["find_code_smells.py"],
    "coupling": ["find_coupling_issues.py"],
}
SIMPLIFIER_CLASS = {
    "overengineering": "speculative-generality",
    "dead_code": "unused-exports-files",
    "duplicates": "copy-paste-clones",
}  # complexity → py.complexity: complexipy owns cognitive-complexity keys


def simplifier_class(category: str, issue: dict) -> str:
    if category == "overengineering" and issue.get("issue_type") == "thin_wrapper":
        return "needless-indirection"
    return SIMPLIFIER_CLASS.get(category) or "py." + category.replace("_", "-")


def simplifier_findings(
    repo: Path, cats: dict[str, list[dict]], keep: set[str], stats: Counter
) -> list[dict]:
    """Every row is `judge: true` (never auto-tier); files outside the census file set are dropped."""
    out = []
    for cat, issues in cats.items():
        for i in issues:
            occ = i.get("occurrences")
            first = occ[0] if occ else i
            file = rel(repo, first.get("file", ""))
            if file not in keep:
                stats["out_of_scope"] += 1
                continue
            kind = (
                i.get("issue_type")
                or i.get("smell_type")
                or i.get("pattern_type")
                or i.get("type")
                or cat
            )
            if occ:
                others = sorted(
                    {f"{rel(repo, o['file'])}:{o.get('line')}" for o in occ[1:]}
                )
                sym = (
                    "~" + others[0].rsplit(":", 1)[0]
                )  # jscpd shape: line-free partner key
                msg = f"duplicate {first.get('name')} of {', '.join(others)}"
            else:
                sym, msg = i.get("name"), i.get("description") or kind
            f = finding(
                simplifier_class(cat, i),
                f"simplifier:{cat}:{kind}",
                file,
                first.get("line"),
                sym,
                msg,
            )
            f["judge"] = True
            out.append(f)
    return out


def adapter_simplifier(ctx: dict) -> tuple[list[dict], dict]:
    repo = ctx["repo"]
    keep = set(source_files(repo, (".py",)))
    if not keep:
        raise Skip("no Python files")
    if not (SIMPLIFIER / "analyze_all.py").exists():
        raise Skip(f"python-simplifier analyzers not found at {SIMPLIFIER}")
    cats: dict[str, list[dict]] = {}
    for cat, (script, *flags) in SIMPLIFIER_RUNS.items():
        r = run(
            [
                sys.executable,
                "-I",
                str(SIMPLIFIER / script),
                str(repo),
                "--format",
                "json",
                *flags,
            ],
            repo,
            timeout=900,
        )
        if not r.stdout.strip():
            raise Skip(f"{script} exit {r.returncode}: {r.stderr.strip()[-300:]}")
        doc = json.loads(r.stdout)
        cats[cat] = doc.get("issues", []) if isinstance(doc, dict) else doc
    stats: Counter = Counter()
    found = simplifier_findings(repo, cats, keep, stats)
    return found, {"files": len(keep), **stats, "versions": {}}


# ---------------------------------------------------------------- py_abstraction_probe (B4b) + py_test_smells (B5)


def pyprobe_findings(records: list[dict], keep: set[str], stats: Counter) -> list[dict]:
    """As TS (C-B4b): only non-exempt param-never-passed ranks; other kinds are judge context in stats."""
    out = []
    for rec in records:
        if rec["file"] not in keep:
            stats["out_of_scope"] += 1
            continue
        kind, ex = rec.get("kind"), rec.get("exempt") or []
        if kind != "param-never-passed" or ex:
            stats[f"context:{kind}" + (":exempt" if ex else "")] += 1
            continue
        ev = rec.get("evidence", {})
        out.append(
            finding(
                "unused-knobs",
                "pyprobe:param-never-passed",
                rec["file"],
                rec.get("line"),
                rec["name"],
                f"optional param never passed by any of {ev.get('callSites', '?')} call sites (default {ev.get('default', '?')})",
            )
        )
    return out


def adapter_pyprobe(ctx: dict) -> tuple[list[dict], dict]:
    repo = ctx["repo"]
    keep = set(source_files(repo, (".py",)))
    if not keep:
        raise Skip("no Python files")
    r = run(
        [
            sys.executable,
            "-I",
            str(Path(__file__).parent / "py_abstraction_probe.py"),
            str(repo),
        ],
        repo,
        timeout=900,
    )
    if r.returncode != 0:
        raise Skip(
            f"py_abstraction_probe exit {r.returncode}: {r.stderr.strip()[-300:]}"
        )
    records = [json.loads(ln) for ln in r.stdout.splitlines() if ln.strip()]
    stats: Counter = Counter()
    found = pyprobe_findings(records, keep, stats)
    return found, {"records": len(records), **stats, "versions": {}}


def pytest_smell_findings(repo: Path, hits: list[dict]) -> list[dict]:
    return [
        finding(
            h["id"],
            f"py_test_smells:{h['probe']}",
            rel(repo, h["file"]),
            h["line"],
            h["test"],
            f"{h['id']}/{h['probe']} in {h['test']}",
        )
        for h in hits
    ]


def adapter_pytestsmells(ctx: dict) -> tuple[list[dict], dict]:
    repo = ctx["repo"]
    files = [
        p
        for p in source_files(repo, (".py",))
        if TEST_PATH.search(p) and Path(p).name != "conftest.py"
    ]
    if not files:
        raise Skip("no Python test files")
    hits = [h for p in files for h in py_test_smells.scan_file(repo / p)]
    return pytest_smell_findings(repo, hits), {"files": len(files), "versions": {}}


# ---------------------------------------------------------------- vulture (B3)

VULTURE = "vulture==2.16"
VULTURE_LINE = re.compile(r"^(.+?):(\d+): (.+?) \((\d+)% confidence")
VULTURE_NAME = re.compile(r"'([^']+)'")
VULTURE_BRANCH = re.compile(r"^(unreachable code|unsatisfiable|redundant if-condition)")


def vulture_findings(repo: Path, text: str, stats: Counter) -> list[dict]:
    out = []
    for ln in text.splitlines():
        m = VULTURE_LINE.match(ln)
        if not m:
            stats["unparsed"] += 1
            continue
        file, line, msg, conf = (
            rel(repo, m.group(1)),
            int(m.group(2)),
            m.group(3),
            m.group(4),
        )
        name = VULTURE_NAME.search(msg)
        cls = "dead-branches" if VULTURE_BRANCH.match(msg) else "unused-exports-files"
        out.append(
            finding(
                cls,
                "vulture",
                file,
                line,
                name.group(1) if name else None,
                f"{msg} ({conf}%)",
            )
        )
    return out


def adapter_vulture(ctx: dict) -> tuple[list[dict], dict]:
    repo = ctx["repo"]
    files = source_files(repo, (".py",))
    if not files:
        raise Skip("no Python files")
    u = uvx()
    text = ""
    for part in chunks(files):
        r = run(
            [u, "-q", VULTURE, *part, "--min-confidence", "80"],
            repo,
            timeout=UVX_TIMEOUT,
        )
        if r.returncode not in (0, 1, 3):  # 3 = dead code found
            raise Skip(f"vulture exit {r.returncode}: {r.stderr.strip()[-300:]}")
        text += r.stdout
    stats: Counter = Counter()
    found = vulture_findings(repo, text, stats)
    return found, {
        "files": len(files),
        **stats,
        "versions": {"vulture": VULTURE.split("==")[1]},
    }


# ---------------------------------------------------------------- project Python env (tools-python.md)


def venv_site(py: Path, repo: Path) -> str:
    r = run(
        [str(py), "-c", "import sysconfig; print(sysconfig.get_paths()['purelib'])"],
        repo,
        timeout=60,
    )
    if r.returncode != 0:
        raise Skip(f"venv python {py} exit {r.returncode}: {r.stderr.strip()[-200:]}")
    return r.stdout.strip()


def py_dep_file(repo: Path) -> Path | None:
    """pyproject.toml when it has a [project] table, else requirements.txt."""
    pp = repo / "pyproject.toml"
    if pp.exists() and "project" in tomllib.loads(pp.read_text()):
        return pp
    req = repo / "requirements.txt"
    return req if req.exists() else None


# the project itself / a local path: installing it runs a build backend that writes the target repo
LOCAL_REQ = re.compile(r"^(?:-e\b|--editable\b|[.~/])|file:|@\s*[.~/]")
REQ_INCLUDE = re.compile(r"^(-r|--requirement|-c|--constraint)(?:\s+|=)(\S+)$")


def req_lines(path: Path, seen: set[Path], dropped: list[str]) -> list[str]:
    """requirements.txt minus LOCAL_REQ lines; `-r` inlined, `-c` made absolute (uv runs outside the repo)."""
    out: list[str] = []
    if path.resolve() in seen:
        return out
    seen.add(path.resolve())
    for raw in path.read_text().replace("\\\n", " ").splitlines():
        ln = re.sub(r"(^|\s)#.*", "", raw).strip()
        if not ln:
            continue
        m = REQ_INCLUDE.match(ln)
        if m and m.group(1) in ("-r", "--requirement"):
            out += req_lines(path.parent / m.group(2), seen, dropped)
        elif m:
            out.append(f"-c {(path.parent / m.group(2)).resolve()}")
        elif LOCAL_REQ.search(ln):
            dropped.append(ln)
        else:
            out.append(ln)
    return out


def dep_lines(dep: Path) -> tuple[list[str], list[str]]:
    """(installable deps-only lines, dropped local lines); dynamic pyproject deps → Skip."""
    dropped: list[str] = []
    if dep.name != "pyproject.toml":
        return req_lines(dep, set(), dropped), dropped
    proj = tomllib.loads(dep.read_text())["project"]
    if "dependencies" in proj.get("dynamic", []):
        raise Skip(
            "pyproject dependencies are dynamic: resolving them runs the build backend"
        )
    deps = proj.get("dependencies", [])
    return [d for d in deps if not LOCAL_REQ.search(d)], [
        d for d in deps if LOCAL_REQ.search(d)
    ]


def build_py_env(repo: Path) -> dict:
    """.venv / venv / an in-repo $VIRTUAL_ENV wins; else a deps-only venv in the cache. Never writes the target repo."""
    venv = os.environ.get("VIRTUAL_ENV")
    # another project's env would mis-resolve imports
    own = (
        [Path(venv)]
        if venv and Path(venv).resolve().is_relative_to(repo.resolve())
        else []
    )
    for d in (repo / ".venv", repo / "venv", *own):
        py = d / "bin" / "python"
        if py.exists():
            return {"python": py, "site": venv_site(py, repo), "source": f"venv {d}"}
    dep = py_dep_file(repo)
    if dep is None:
        raise Skip("no project venv and no pyproject [project] / requirements.txt")
    uv = shutil.which("uv")
    if not uv:
        raise Skip("no project venv and uv not on PATH")
    lines, dropped = dep_lines(dep)
    h = hashlib.sha256("\n".join(lines).encode())
    for ln in lines:
        if ln.startswith("-c "):
            h.update(Path(ln[3:]).read_bytes())
    env = CACHE_ROOT / f"pyenv-{h.hexdigest()[:12]}"
    py = env / "bin" / "python"
    CACHE_ROOT.mkdir(parents=True, exist_ok=True)
    with (CACHE_ROOT / f"{env.name}.lock").open("w") as lock:
        # released on close; a concurrent census waits here, then sees .ok
        fcntl.flock(lock, fcntl.LOCK_EX)
        if not (env / ".ok").exists():
            shutil.rmtree(env, ignore_errors=True)  # a killed build's leftovers
            with tempfile.TemporaryDirectory(prefix="ai-debt-pyenv-") as td:
                req = Path(td) / "requirements.txt"
                req.write_text("".join(f"{ln}\n" for ln in lines))
                steps = [([uv, "venv", "-q", str(env)], repo)]
                if lines:
                    steps.append(
                        (
                            [uv, "pip", "install", "-q", "--no-build"]
                            + ["--python", str(py), "-r", str(req)],
                            Path(td),
                        )
                    )
                for cmd, cwd in steps:
                    r = run(cmd, cwd, timeout=UVX_TIMEOUT)
                    if r.returncode != 0:
                        shutil.rmtree(env, ignore_errors=True)
                        raise Skip(
                            f"pyenv build exit {r.returncode}: {r.stderr.strip()[-300:]}"
                        )
            (env / ".ok").touch()
    note = f" ({len(dropped)} local lines dropped)" if dropped else ""
    return {
        "python": py,
        "site": venv_site(py, repo),
        "source": f"{env.name} ← {dep.name}{note}",
    }


def py_env(ctx: dict) -> dict:
    """Built once per census; basedpyright and deptry share it (a failed build skips both)."""
    if "pyenv" not in ctx:
        try:
            ctx["pyenv"] = build_py_env(ctx["repo"])
        except Skip as e:
            ctx["pyenv"] = e
        except (subprocess.TimeoutExpired, OSError, ValueError) as e:
            ctx["pyenv"] = Skip(f"{type(e).__name__}: {e}")
    if isinstance(ctx["pyenv"], Skip):
        raise ctx["pyenv"]
    return ctx["pyenv"]


# ---------------------------------------------------------------- basedpyright (B1, B7)

BASEDPYRIGHT = "basedpyright==1.40.2"
BP_CLASS = {
    "reportUnnecessaryIsInstance": "misplaced-defensiveness",
    "reportUnnecessaryComparison": "misplaced-defensiveness",
    "reportUnnecessaryCast": "misplaced-defensiveness",
    "reportUnnecessaryContains": "misplaced-defensiveness",
    "reportUnreachable": "dead-branches",
    "reportUnusedCoroutine": "concurrency-correctness",
    "reportDeprecated": "deprecated-api",
    "reportCallInDefaultInitializer": "clock-tz-handling",
    "reportAttributeAccessIssue": "hallucinated-internal-symbol",
}
BP_UNKNOWN_IMPORT = re.compile(r'^"([^"]+)" is unknown import symbol')
CLOCK_CALL = re.compile(
    r"^(?:\w+\.)*(?:now|utcnow|today|time|monotonic|perf_counter)(?:_ns)?\("
)


def span_text(lines: list[str], rng: dict) -> str:
    s, e = rng["start"], rng["end"]
    if s["line"] >= len(lines):
        return ""
    text = lines[s["line"]]
    return (
        text[s["character"] : e["character"]]
        if e["line"] == s["line"]
        else text[s["character"] :]
    )


def basedpyright_findings(repo: Path, diags: list[dict], stats: Counter) -> list[dict]:
    """Attribute access → only `unknown import symbol`; call-in-default → only wall-clock reads (B1)."""
    out, cache = [], {}
    for d in diags:
        rule = d.get("rule")
        cls = BP_CLASS.get(rule or "")
        if cls is None:
            stats["unmapped"] += 1
            continue
        file, msg = rel(repo, d["file"]), d["message"].split("\n")[0]
        sym = None
        if rule == "reportAttributeAccessIssue":
            m = BP_UNKNOWN_IMPORT.match(msg)
            if not m:
                stats["exempt:attribute-access"] += 1
                continue
            sym = m.group(1)
        elif rule == "reportCallInDefaultInitializer":
            if file not in cache:
                cache[file] = read_lines(repo / file)
            text = span_text(cache[file], d["range"])
            if not CLOCK_CALL.match(text):
                stats["exempt:non-clock-default"] += 1
                continue
            sym = text.split("(")[0]
        out.append(
            finding(
                cls,
                f"basedpyright:{rule}",
                file,
                d["range"]["start"]["line"] + 1,
                sym,
                f"{rule}: {msg}",
            )
        )
    return out


def adapter_basedpyright(ctx: dict) -> tuple[list[dict], dict]:
    repo, tmp = ctx["repo"], ctx["tmp"]
    files = source_files(repo, (".py",))
    if not files:
        raise Skip("no Python files")
    u, env = uvx(), py_env(ctx)
    cfg = tmp / "pyrightconfig.json"
    cfg.write_text(
        json.dumps(
            {
                "typeCheckingMode": "off",
                "extraPaths": [str(repo), str(repo / "src")],
                **dict.fromkeys(BP_CLASS, "warning"),
            }
        )
    )
    diags: list[dict] = []
    for part in chunks(files):
        r = run(
            [
                u,
                "-q",
                "--from",
                BASEDPYRIGHT,
                "basedpyright",
                "--outputjson",
                "-p",
                str(cfg),
                "--pythonpath",
                str(env["python"]),
                *part,
            ],
            repo,
            timeout=UVX_TIMEOUT,
        )
        if r.returncode not in (0, 1):  # 1 = errors reported
            raise Skip(
                f"basedpyright exit {r.returncode}: {(r.stderr or r.stdout).strip()[-300:]}"
            )
        diags += json.loads(r.stdout)["generalDiagnostics"]
    stats: Counter = Counter()
    found = basedpyright_findings(repo, diags, stats)
    return found, {
        "files": len(files),
        "pyenv": env["source"],
        **stats,
        "versions": {"basedpyright": BASEDPYRIGHT.split("==")[1]},
    }


# ---------------------------------------------------------------- deptry (B3, B7)

DEPTRY = "deptry==0.25.1"
DEPTRY_CLASS = {
    "DEP001": "undeclared-import",
    "DEP003": "undeclared-import",
    "DEP002": "unused-deps",
    "DEP005": "unused-deps",
}


def deptry_findings(
    repo: Path, rows: list[dict], dep_name: str, stats: Counter
) -> list[dict]:
    """A location-less row (DEP002 unused) lands on the dep file deptry read."""
    out = []
    for e in rows:
        code = e["error"]["code"]
        cls = DEPTRY_CLASS.get(code)
        if cls is None:
            stats[f"unmapped:{code}"] += 1
            continue
        loc = e.get("location") or {}
        out.append(
            finding(
                cls,
                f"deptry:{code}",
                rel(repo, loc["file"]) if loc.get("file") else dep_name,
                loc.get("line"),
                e["module"],
                f"{code}: {e['error']['message']}",
            )
        )
    return out


def adapter_deptry(ctx: dict) -> tuple[list[dict], dict]:
    """deptry has no --python-path: a PYTHONPATH sitecustomize adds the project env's site-packages so its metadata resolves."""
    repo, tmp = ctx["repo"], ctx["tmp"]
    if not source_files(repo, (".py",)):
        raise Skip("no Python files")
    dep = py_dep_file(repo)
    if dep is None:
        raise Skip("no pyproject [project] / requirements.txt")
    u, env = uvx(), py_env(ctx)
    out, site = tmp / "deptry.json", tmp / "deptry-site"
    site.mkdir(
        exist_ok=True
    )  # appended after deptry's own deps: a project click==7 can't shadow deptry's
    (site / "sitecustomize.py").write_text(
        f"import site\nsite.addsitedir({env['site']!r})\n"
    )
    r = run(
        [u, "-q", DEPTRY, ".", "--json-output", str(out)]
        + [
            "--extend-exclude",
            LANG_SKIP.pattern,
            "--extend-exclude",
            SCAN_SKIP.pattern,
        ],
        repo,
        env={**os.environ, "PYTHONPATH": str(site)},
        timeout=UVX_TIMEOUT,
    )
    if r.returncode not in (0, 1) or not out.exists():  # 1 = issues found
        raise Skip(f"deptry exit {r.returncode}: {r.stderr.strip()[-300:]}")
    stats: Counter = Counter()
    found = deptry_findings(repo, json.loads(out.read_text()), dep.name, stats)
    return found, {
        "pyenv": env["source"],
        **stats,
        "versions": {"deptry": DEPTRY.split("==")[1]},
    }


# ---------------------------------------------------------------- grimp (B4d)

GRIMP = "grimp==3.19"
GRIMP_SKIP_PKG = {"tests", "test"}


def grimp_roots(repo: Path) -> list[tuple[str, Path]]:
    """[tool.importlinter] root_packages wins; else `__init__.py` dirs at the repo root and under src/."""
    pp = repo / "pyproject.toml"
    tool = tomllib.loads(pp.read_text()).get("tool") if pp.exists() else None
    cfg = tool.get("importlinter") if isinstance(tool, dict) else None
    cfg = cfg if isinstance(cfg, dict) else {}
    named, one = cfg.get("root_packages"), cfg.get("root_package")
    if not (
        named and isinstance(named, list) and all(isinstance(p, str) for p in named)
    ):
        named = [one] if one and isinstance(one, str) else []  # malformed → auto-detect
    if named:
        return [
            (
                p,
                next(
                    (b for b in (repo / "src", repo) if (b / p.split(".")[0]).exists()),
                    repo,
                ),
            )
            for p in named
        ]
    return [
        (i.parent.name, base)
        for base in (repo, repo / "src")
        for i in sorted(base.glob("*/__init__.py"))
        if i.parent.name.isidentifier() and i.parent.name not in GRIMP_SKIP_PKG
    ]


def module_file(repo: Path, base: Path, module: str) -> str:
    p = base / module.replace(".", "/")
    return rel(repo, str(p / "__init__.py" if p.is_dir() else p.with_suffix(".py")))


def grimp_findings(
    repo: Path, base: Path, rows: list[dict], stats: Counter
) -> list[dict]:
    out = []
    for r in rows:
        kind = r["id"]
        if kind == "import-cycle":
            a, b = r["cut"]
            out.append(
                finding(
                    kind,
                    "grimp:import-cycle",
                    module_file(repo, base, a),
                    r.get("line"),
                    f"{a}->{b}",
                    f"import cycle among {r['package']}'s children; proposed cut {a} → {b}",
                )
            )
        elif kind in ("protected-member-access", "layering-violation"):
            out.append(
                finding(
                    kind,
                    f"grimp:{r['kind']}",
                    module_file(repo, base, r["importer"]),
                    None,
                    r["imported"],
                    f"{r['kind']}: {r['importer']} imports {r['imported']}",
                )
            )
        else:
            stats["unmapped"] += 1
    return out


def adapter_grimp(ctx: dict) -> tuple[list[dict], dict]:
    repo = ctx["repo"]
    if not source_files(repo, (".py",)):
        raise Skip("no Python files")
    roots = grimp_roots(repo)
    if not roots:
        raise Skip(
            "no root package: no [tool.importlinter] root_packages, no __init__.py dir at root or src/"
        )
    u = uvx()
    stats: Counter = Counter()
    found: list[dict] = []
    for pkg, base in roots:
        r = run(
            [
                u,
                "-q",
                "--with",
                GRIMP,
                "python",
                "-I",
                str(Path(__file__).parent / "grimp_census.py"),
                pkg,
                str(base),
            ],
            repo,
            timeout=UVX_TIMEOUT,
        )
        if r.returncode != 0:
            raise Skip(f"grimp {pkg} exit {r.returncode}: {r.stderr.strip()[-300:]}")
        found += grimp_findings(repo, base, json.loads(r.stdout), stats)
    return found, {
        "packages": [p for p, _ in roots],
        **stats,
        "versions": {"grimp": GRIMP.split("==")[1]},
    }


# ---------------------------------------------------------------- ast-grep Python rules (B1, B3, B4a, B7)

PY_SG_CLASS = {
    "except-literal-return-py": (
        "swallowed-exception",
        "except handler returns a literal without log/re-raise",
    ),
    "unbounded-select-py": (
        "unbounded-fetch",
        "SELECT without LIMIT / .select() without .range()/.limit() (judge)",
    ),
    "list-membership-in-loop-py": (
        "inefficient-logic",
        "list membership + append in one loop: O(n²), use a set",
    ),
}
PY_TEST_FILE = re.compile(
    r"(^|/)(tests?/|test_[^/]*\.py$|[^/]*_test\.py$|conftest\.py$)"
)


def astgrep_py_findings(rows: list[dict], stats: Counter) -> list[dict]:
    """Python twin of astgrep_findings; flag calls in test files are exempt (the TS matcher-callee carve-out)."""
    out, flags, fns = [], [], []
    escapes: dict[str, Counter] = {}
    ctx_loops: dict[str, list[tuple[int, int, str]]] = {}
    for r in rows:
        if r["ruleId"] == "io-loop-ctx-py":
            b = r["range"]["byteOffset"]
            ctx_loops.setdefault(r["file"], []).append(
                (b["start"], b["end"], r["text"])
            )
    for r in rows:
        rid, file, line = r["ruleId"], r["file"], r["range"]["start"]["line"] + 1
        if rid == "type-escape-py":
            t = r["text"].strip()
            escapes.setdefault(file, Counter())[
                "ignore" if t.startswith("#") else "Any" if t == "Any" else "cast"
            ] += 1
        elif rid == "flag-call-Python":
            if PY_TEST_FILE.search(file):
                stats["flag_exempt:test-file"] += 1
            else:
                flags.append(r)
        elif rid == "fn-top-python":
            fns.append(r)
        elif rid == "const-bool-flag-py":
            name = r["text"].split("=", 1)[0].strip()
            out.append(
                finding(
                    "dead-branches.const-flag",
                    f"astgrep:{rid}",
                    file,
                    line,
                    name,
                    f"module-level constant flag {r['text'].strip()} — one branch arm is dead",
                )
            )
        elif rid == "io-in-loop-py":
            start = r["range"]["byteOffset"]["start"]
            loops = [lp for lp in ctx_loops.get(file, []) if lp[0] <= start < lp[1]]
            loop = min(loops, key=lambda lp: lp[1] - lp[0], default=None)
            why = loop_exemption(loop[2], py=True) if loop else None
            if why:
                stats[f"io_exempt:{why}"] += 1
                continue
            call = " ".join(r["text"].split())
            out.append(
                finding(
                    "io-in-loop",
                    f"astgrep:{rid}",
                    file,
                    line,
                    call[:60],
                    f"IO call inside a loop (N+1 candidate): {call[:120]}",
                )
            )
        elif rid in PY_SG_CLASS:
            cls, what = PY_SG_CLASS[rid]
            out.append(finding(cls, f"astgrep:{rid}", file, line, None, what))
        elif rid != "io-loop-ctx-py":
            stats["unmapped"] += 1
    for file, c in sorted(escapes.items()):
        total = sum(c.values())
        stats["type_escapes"] += total
        out.append(
            finding(
                "type-escape",
                "astgrep:type-escape-py",
                file,
                None,
                None,
                f"{total} type escapes ({c['Any']} Any, {c['cast']} cast, {c['ignore']} type: ignore) — count ratchet",
                count=total,
            )
        )
    return out + flag_findings(flags, fns, stats)


def adapter_astgrep_py(ctx: dict) -> tuple[list[dict], dict]:
    repo, tools = ctx["repo"], ctx["tools"]
    files = source_files(repo, (".py",))
    if not files:
        raise Skip("no Python files")
    sg = bin_of(tools, "ast-grep")
    rows: list[dict] = []
    for part in chunks(files):
        r = run(
            [
                str(sg),
                "scan",
                "-c",
                str(TOOLS / "sgconfig.yml"),
                "--json=stream",
                *part,
            ],
            repo,
            timeout=600,
        )
        if r.returncode not in (0, 1):
            raise Skip(f"ast-grep exit {r.returncode}: {r.stderr.strip()[-300:]}")
        for ln in r.stdout.splitlines():
            if ln.strip():
                row = json.loads(ln)
                row["file"] = rel(repo, row["file"])
                rows.append(row)
    stats: Counter = Counter()
    found = astgrep_py_findings(rows, stats)
    return found, {
        "files": len(files),
        **stats,
        "versions": {"@ast-grep/cli": pkg_version(tools, "@ast-grep/cli")},
    }


# ---------------------------------------------------------------- core

ADAPTERS = {
    "eslint": adapter_eslint,
    "knip": adapter_knip,
    "depcruise": adapter_depcruise,
    "astgrep": adapter_astgrep,
    "tsprobe": adapter_tsprobe,
    "tsc": adapter_tsc,
    "stylelint": adapter_stylelint,
    "scc": adapter_scc,
    "jscpd": adapter_jscpd,
    "gitleaks": adapter_gitleaks,
    "agnix": adapter_agnix,
    "comments": adapter_comments,
    "cite": adapter_cite,
    "shellcheck": adapter_shellcheck,
    "sh_fn_metrics": adapter_sh_fn_metrics,
    "bats_smells": adapter_bats_smells,
    "shfmt": adapter_shfmt,
    "ruff": adapter_ruff,
    "complexipy": adapter_complexipy,
    "simplifier": adapter_simplifier,
    "pyprobe": adapter_pyprobe,
    "pytestsmells": adapter_pytestsmells,
    "vulture": adapter_vulture,
    "basedpyright": adapter_basedpyright,
    "deptry": adapter_deptry,
    "grimp": adapter_grimp,
    "astgrep-py": adapter_astgrep_py,
}
NODE_ADAPTERS = {
    "eslint",
    "knip",
    "depcruise",
    "astgrep",
    "tsprobe",
    "tsc",
    "stylelint",
    "jscpd",
    "agnix",
    "comments",
    "astgrep-py",
}
MULTI = ["scc", "jscpd", "gitleaks", "agnix", "comments", "cite"]
# file-gated: every stack runs them, each skips itself when the repo has no shell / Python files.
SH = ["shellcheck", "sh_fn_metrics", "bats_smells", "shfmt"]
PY = [
    "ruff",
    "complexipy",
    "simplifier",
    "pyprobe",
    "pytestsmells",
    "vulture",
    "basedpyright",
    "deptry",
    "grimp",
    "astgrep-py",
]  # ruff first: complexipy reads its ccn
# depcruise before astgrep: barrel rows read its importer counts.
STACK_ADAPTERS = {
    "ts": [
        "eslint",
        "knip",
        "depcruise",
        "astgrep",
        "tsprobe",
        "tsc",
        "stylelint",
        *SH,
        *PY,
        *MULTI,
    ],
    "py": [*PY, *SH, *MULTI],
    "sh": [*SH, *PY, *MULTI],
}
DEFERRED = {
    "jscpd-semantic": "changed scope only (repo-wide >600 s, C-B2): run by hand per tools-multi.md",
    "sh_fanin": "not shipped: sh_fanin_probe.py is not built (B4b TRIAL), never in the default census",
}
# catalog.md detectors with no census producer → a skipped "not built" row (stack "any" = every stack), never clean.
NOT_BUILT = {
    "rls_static": (("supabase-rls-client-secrets",), "any", "rls_static.py (B7)"),
    "osv-scanner": (("vuln-deps",), "any", "osv-scanner@2.5.1 (C-B7)"),
    "dep_probe": (
        ("hallucinated-dependency", "unpinned-added-dep"),
        "any",
        "dep_probe.py (B7)",
    ),
    "instr_probe": (("instruction-file-rot",), "any", "instr_probe.py (B6)"),
    "residue-twin-file": (
        ("parallel-implementations",),
        "any",
        "residue_probe.py twin-file arm (B3)",
    ),
    "astgrep-satd-agent": (("agent-satd",), "any", "ast-grep satd-agent-* (C-B6)"),
    "fakegreen-diff": (
        ("test-edits-in-refactor",),
        "any",
        "slice-diff guard only (fakegreen --diff at qimpag time)",
    ),
    "literal_census": (("magic-literals",), "ts", "literal_census.py (C-B2)"),
    "regexp-redos": (
        ("redos-untrusted-input",),
        "ts",
        "eslint-plugin-regexp no-super-linear-backtracking (C-B7)",
    ),
    "unbounded-select": (
        ("unbounded-fetch",),
        "ts",
        "ast-grep unbounded-select-ts (DROP as-is, C-B7)",
    ),
    "private_escape": (("protected-member-access",), "ts", "private_escape.mjs (B4d)"),
    "unused_class_members2": (
        ("unused-exports-files",),
        "ts",
        "unused_class_members2.mjs (C-B3)",
    ),
}
LEGACY_TOOL_ADAPTER = {
    "py_test_smells": "pytestsmells"
}  # pre-`adapter`-field census files


def not_built_rows(repo: Path, stack: str) -> list[dict]:
    rows = [
        {"adapter": a, "status": "skipped", "reason": f"not built: {what}"}
        for a, (_cls, st, what) in NOT_BUILT.items()
        if st in ("any", stack)
    ]
    ts = pkg_version(repo, "typescript") if stack == "ts" else None
    if ts and ts.split(".")[0].isdigit() and int(ts.split(".")[0]) >= 7:
        rows.append(
            {
                "adapter": "oxlint",
                "status": "skipped",
                "reason": f"oxlint path not built: target TypeScript {ts} ≥7 needs oxlint --type-aware",
            }
        )
    return rows


def detect_stack(repo: Path) -> str:
    if (repo / "package.json").exists() or (repo / "tsconfig.json").exists():
        return "ts"
    if any((repo / n).exists() for n in ("pyproject.toml", "setup.py", "setup.cfg")):
        return "py"
    return "sh"


def counts(findings: list[dict]) -> Counter:
    c: Counter = Counter()
    for f in findings:
        c[f["key"]] += f.get("count", 1)
    return c


def ok_adapters(doc: dict) -> set[str]:
    """`degraded` adapters are partial runs: never compared."""
    return {
        a for a, s in doc["meta"].get("adapters", {}).items() if s.get("status") == "ok"
    }


def adapter_of(f: dict) -> str:
    if "adapter" in f:
        return f["adapter"]
    t: str = f["tool"].split(":")[0]
    return LEGACY_TOOL_ADAPTER.get(t) or t


def delta(old: dict, new: dict) -> dict:
    """Per-key count change (key = class::file::symbol) over adapters that ran in both censuses; others land in incomparable_adapters."""
    ok = ok_adapters
    both = ok(old) & ok(new)
    of = [f for f in old["findings"] if adapter_of(f) in both]
    nf = [f for f in new["findings"] if adapter_of(f) in both]
    oc, nc = counts(of), counts(nf)
    keys = {
        k: {"old": oc[k], "new": nc[k], "d": nc[k] - oc[k]}
        for k in sorted(oc.keys() | nc.keys())
        if oc[k] != nc[k]
    }
    ocls, ncls = Counter(), Counter()
    for fs, c in ((of, ocls), (nf, ncls)):
        for f in fs:
            c[f["class"]] += f.get("count", 1)
    classes = {
        c: {"old": ocls[c], "new": ncls[c], "d": ncls[c] - ocls[c]}
        for c in sorted(ocls.keys() | ncls.keys())
    }
    return {
        "since_head": old["meta"].get("head_sha"),
        "compared_adapters": sorted(both),
        "incomparable_adapters": sorted((ok(old) | ok(new)) - both),
        "keys": keys,
        "classes": classes,
    }


def census(repo: Path, stack: str) -> dict:
    stack = detect_stack(repo) if stack == "auto" else stack
    head = run(["git", "-C", str(repo), "rev-parse", "HEAD"], repo)
    findings, skipped, adapters, versions = [], [], {}, {}
    # (class, file, line) an earlier adapter already emitted
    claimed: set[tuple[str, str, int]] = set()
    deduped = 0
    tmp = Path(tempfile.mkdtemp(prefix="ai-debt-census-"))
    try:
        ctx = {"repo": repo, "tmp": tmp, "tools": None, "stack": stack}
        tools_err = None
        if NODE_ADAPTERS & set(STACK_ADAPTERS[stack]):
            try:
                ctx["tools"] = provision()
            except Skip as e:
                tools_err = str(e)
        for name in STACK_ADAPTERS[stack]:
            t0 = time.monotonic()
            try:
                if name in NODE_ADAPTERS and tools_err:
                    raise Skip(f"tools provisioning: {tools_err}")
                found, stats = ADAPTERS[name](ctx)
            except Skip as e:
                skipped.append({"adapter": name, "status": "skipped", "reason": str(e)})
                adapters[name] = {"status": "skipped"}
                continue
            except (subprocess.TimeoutExpired, OSError, ValueError, KeyError) as e:
                skipped.append(
                    {
                        "adapter": name,
                        "status": "skipped",
                        "reason": f"{type(e).__name__}: {e}",
                    }
                )
                adapters[name] = {"status": "skipped"}
                continue
            versions.update(stats.pop("versions", {}))
            site = [(f["class"], f["file"], f["line"]) for f in found]
            kept = [
                f for f, k in zip(found, site) if f["line"] is None or k not in claimed
            ]
            deduped += len(found) - len(kept)
            claimed.update(k for k in site if k[2] is not None)
            found = kept
            for f in found:  # the delta's comparability key (tool prefixes drift)
                f["adapter"] = name
            findings += found
            adapters[name] = {
                "status": "degraded" if stats.get("degraded") else "ok",
                "findings": len(found),
                "seconds": round(time.monotonic() - t0, 1),
                **stats,
            }
        skipped += [
            {"adapter": a, "status": "skipped", "reason": why}
            for a, why in DEFERRED.items()
        ]
        skipped += not_built_rows(repo, stack)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    findings.sort(
        key=lambda f: (f["tier"], f["class"], f["file"], f["line"] or 0, f["key"])
    )
    return {
        "meta": {
            "repo": str(repo),
            "head_sha": head.stdout.strip() or None,
            "stack": stack,
            "tool_versions": versions,
            "adapters": adapters,
            "deduped": deduped,
            "generated": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        },
        "findings": findings,
        "skipped": skipped,
        "delta": None,
    }


def summary(doc: dict) -> str:
    lines = [
        f"census {doc['meta']['repo']} @ {(doc['meta']['head_sha'] or '?')[:9]} stack={doc['meta']['stack']}"
    ]
    for name, s in doc["meta"]["adapters"].items():
        lines.append(
            f"  adapter {name}: {s['status']}"
            + (
                f" findings={s['findings']} {s['seconds']}s"
                if s["status"] in ("ok", "degraded")
                else ""
            )
            + (f" — {s['degraded']}" if s["status"] == "degraded" else "")
        )
    for s in doc["skipped"]:
        lines.append(f"  skipped {s['adapter']}: {s['reason']}")
    for cls, n in sorted(
        Counter(f["class"] for f in doc["findings"]).items(),
        key=lambda kv: (TIER[kv[0]], kv[0]),
    ):
        lines.append(f"  class {cls} (tier {TIER[cls]}): {n}")
    if doc["delta"] is not None:
        ch = {c: v for c, v in doc["delta"]["classes"].items() if v["d"]}
        lines.append(
            f"  delta: {len(doc['delta']['keys'])} keys changed; class d≠0: {ch or 'none'}"
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    ap.add_argument("repo", type=Path)
    ap.add_argument("--stack", choices=["ts", "py", "sh", "auto"], default="auto")
    ap.add_argument("--since", type=Path)
    ap.add_argument("--out", type=Path)
    a = ap.parse_args(argv)
    repo = a.repo.resolve()
    if not repo.is_dir():
        ap.error(f"not a directory: {repo}")
    g = run(["git", "rev-parse", "--is-inside-work-tree"], repo)
    if (
        g.returncode != 0 or g.stdout.strip() != "true"
    ):  # .git/ or bare: exit 0, "false"
        ap.error(
            f"not a git work tree (git-scoped adapters would report 0): {repo} {g.stderr.strip()[-200:]}"
        )
    doc = census(repo, a.stack)
    if a.since:
        doc["delta"] = delta(json.loads(a.since.read_text()), doc)
    text = json.dumps(doc, indent=1)
    if a.out:
        a.out.write_text(text + "\n")
    else:
        print(text)
    print(summary(doc), file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
