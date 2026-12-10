"""Language-agnostic adapters: recorded tool output -> findings, each with a clean input that must stay empty."""

import importlib
import re
import sys
from collections import Counter
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

census = importlib.import_module("census")
FIXTURE = HERE / "fixtures" / "tsfx"


def clone(a, a0, a1, b, b0, b1):
    return {
        "kind": "exact",
        "tokens": 60,
        "firstFile": {"name": a, "start": a0, "end": a1},
        "secondFile": {"name": b, "start": b0, "end": b1},
    }


def test_jscpd_drops_self_overlap_and_import_lists(tmp_path):
    (tmp_path / "a.ts").write_text(
        "import {\n  x,\n  y,\n} from './m';\n" + "f();\n" * 20
    )
    (tmp_path / "b.ts").write_text("g();\n" * 20)
    dups = [
        clone("a.ts", 5, 10, "b.ts", 1, 6),
        clone("a.ts", 5, 10, "a.ts", 12, 17),
        clone("a.ts", 1, 4, "b.ts", 1, 4),
    ]
    stats = Counter()
    found = census.jscpd_findings(tmp_path, dups, stats)
    assert [f["key"] for f in found] == ["copy-paste-clones::a.ts::~b.ts"]
    assert (stats["exempt_overlap"], stats["exempt_import"]) == (1, 1)
    assert census.jscpd_findings(tmp_path, dups[1:], Counter()) == []


def leak(rule, file, line=2):
    return {
        "RuleID": rule,
        "File": f"/r/{file}",
        "StartLine": line,
        "Description": "d",
        "Secret": "SEKRIT",
        "Match": "k=SEKRIT",
    }


def test_gitleaks_routes_supabase_rules_and_unranks_gitignored_env():
    leaks = [leak("supabase-secret-key", ".env.prod"), leak("jwt", "src/a.ts")]
    stats = Counter()
    found = census.gitleaks_findings(Path("/r"), leaks, {".env.prod"}, stats)
    assert [(f["class"], f.get("unranked", False)) for f in found] == [
        ("supabase-rls-client-secrets", True),
        ("hardcoded-secret", False),
    ]
    assert not any("SEKRIT" in f["msg"] for f in found)
    assert census.gitleaks_findings(Path("/r"), [], set(), Counter()) == []


def test_bundled_jwt_rule_has_no_capturing_group():
    toml = (census.TOOLS / "gitleaks-census.toml").read_text()
    regexes = re.findall(r"^regex = '''(.+)'''$", toml, re.MULTILINE)
    assert regexes and all(re.compile(r).groups == 0 for r in regexes)


def test_gitleaks_config_extends_the_repo_config(tmp_path):
    (tmp_path / ".gitleaks.toml").write_text("")
    cfg, _ = census.gitleaks_config(tmp_path, tmp_path)
    assert cfg.read_text().startswith(
        f'[extend]\npath = "{tmp_path / ".gitleaks.toml"}"'
    )


def test_agnix_keeps_rot_rules_only(tmp_path):
    (tmp_path / "skills" / "vend").mkdir(parents=True)
    (tmp_path / "skills" / "vend" / "SKILL.md").write_text("---\nversion: 1\n---\n")
    diags = [
        {"rule": "REF-002", "file": "CLAUDE.md", "line": 3, "message": "x"},
        {"rule": "XP-SK-001", "file": "skills/a/SKILL.md", "message": "x"},
        {"rule": "AS-020", "file": "skills/a/SKILL.md", "message": "x"},
        {"rule": "REF-001", "file": "skills/vend/SKILL.md", "message": "x"},
        {"rule": "REF-001", "file": "a.md", "message": "not found: @1.12.1"},
    ]
    stats = Counter()
    found = census.agnix_findings(tmp_path, diags, stats)
    assert [f["key"] for f in found] == ["instruction-file-rot::CLAUDE.md::REF-002"]
    assert stats["vendored_skill"] == stats["exempt_version_ref"] == 1
    assert census.agnix_findings(tmp_path, diags[1:], Counter()) == []


def cm(rule, text, line=0):
    return {
        "ruleId": rule,
        "file": "src/a.ts",
        "text": text,
        "range": {"start": {"line": line}},
    }


def test_comment_rows_hist_judge_convo_block():
    found = census.comment_findings(
        [
            cm("hist-comment-typescript", "// (was: 3)", 4),
            cm("convo-comment-tsx", "// as requested"),
        ],
        Counter(),
    )
    assert [(f["class"], f["line"], f.get("block")) for f in found] == [
        ("comment-saturation.hist", 5, None),
        ("comment-saturation.convo", 1, True),
    ]
    assert (
        census.comment_findings([cm("narrate-comment-tsx", "// now we")], Counter())
        == []
    )


DOC = """See `src/gone.ts` and [plan](plans/old.md).
`src/never.ts` was never here; `memory/project_state.md`; `MU/SMH`; `.test.ts`.
`src/gone.ts` was deleted in the cleanup.
Run `npm run -s probe:x` and `npm run live`.
"""


def test_cite_git_deleted_tier_with_parser_fixes_and_negation():
    tracked = {"README.md", "docs/guide.md", "src/live.ts", "package.json"}
    deleted = {"src/gone.ts", "docs/plans/old.md", "memory/project_state.md"}
    scripts = {"package.json": ({"live"}, {"probe:x", "live"})}
    stats = Counter()
    rows = census.cite_findings(
        {"docs/guide.md": DOC}, tracked, deleted, scripts, stats
    )
    assert [(r[1], r[2]) for r in rows] == [
        (1, "plans/old.md"),
        (1, "src/gone.ts"),
        (4, "npm run -s probe:x"),
    ]
    assert stats["exempt_negation"] == 1 and stats["missing_not_deleted"] == 1
    clean = DOC.replace("src/gone.ts", "src/live.ts").replace(
        "plans/old.md", "../src/live.ts"
    )
    assert (
        census.cite_findings(
            {"docs/guide.md": clean.replace("probe:x", "live")},
            tracked,
            deleted,
            scripts,
            Counter(),
        )
        == []
    )


def fc(callee, args, file="src/use.ts", line=0):
    multi = []
    for a in args:
        multi += [{"text": a}, {"text": ","}]
    return {
        "ruleId": "flag-call-TypeScript",
        "file": file,
        "range": {"start": {"line": line}},
        "metaVariables": {
            "single": {"CALLEE": {"text": callee}},
            "multi": {"ARGS": multi[:-1]},
        },
    }


def top(name, file, line=0, lang="TypeScript"):
    return {
        "ruleId": "fn-top-typescript",
        "file": file,
        "language": lang,
        "range": {"start": {"line": line}},
        "metaVariables": {"single": {"NAME": {"text": name}}},
    }


def test_flag_call_mode_flags_resolve_to_the_definition():
    rows = [
        top("paint", "src/lib.ts", 9),
        fc("paint", ["x", "true"]),
        fc("paint", ["y", "false"], line=3),
        fc("expect(v).toBe", ["true"]),
        fc("expect(v).toBe", ["false"]),
        fc("keep", ["true"]),
        fc("keep", ["true"]),
    ]
    stats = Counter()
    found = census.astgrep_findings(rows, Counter(), stats)
    assert [(f["key"], f["line"], f["count"]) for f in found] == [
        ("param-sprawl::src/lib.ts::paint#1", 10, 2)
    ]
    assert stats["flag_exempt:matcher"] == 2 and stats["constant_flag_slots"] == 1
    assert census.astgrep_findings(rows[:2] + rows[3:], Counter(), Counter()) == []


def test_same_name_families_need_two_files_and_skip_entry_names():
    rows = [
        top("quantile", "src/a.ts"),
        top("quantile", "scripts/b.ts", 4),
        top("GET", "api/x.ts"),
        top("GET", "api/y.ts"),
        top("escLeg", "public/a.js", lang="JavaScript"),
        top("escLeg", "src/c.ts"),
    ]
    found = census.astgrep_findings(rows, Counter(), Counter())
    assert [(f["key"], f["count"]) for f in found] == [
        ("repo-helper-reimplementation::scripts/b.ts::quantile", 2)
    ]
    assert census.astgrep_findings(rows[2:], Counter(), Counter()) == []


def tool_cache():
    cache = census.CACHE_ROOT / f"tools-{census.lock_hash()}"
    if not (cache / ".ok").exists():
        pytest.skip(f"tool cache not provisioned: {cache}")
    return cache


def test_tsc_forces_unused_flags_when_the_tsconfig_lacks_them(tmp_path):
    found, stats = census.adapter_tsc(
        {"repo": FIXTURE, "tmp": tmp_path, "tools": tool_cache()}
    )
    assert stats["forced_on_cli"] == ["noUnusedLocals", "noUnusedParameters"]
    assert sorted(f["key"] for f in found) == [
        "unused-locals-params::src/unused.ts::h",
        "unused-locals-params::src/unused.ts::scale",
    ]
