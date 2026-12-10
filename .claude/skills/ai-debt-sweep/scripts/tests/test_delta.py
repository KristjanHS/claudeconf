"""R19 business rule: key = class::file::symbol (<module> at module scope), complexity key = file::fn@line."""

import importlib
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

census = importlib.import_module("census")


def doc(findings, adapters=("eslint", "knip")):
    return {
        "meta": {
            "head_sha": "abc",
            "adapters": {a: {"status": "ok"} for a in adapters},
        },
        "findings": findings,
    }


def test_key_module_scope_and_function_scope():
    assert census.finding("shadowed-variable", "eslint:x", "src/a.ts", 3, None, "m")[
        "key"
    ] == ("shadowed-variable::src/a.ts::<module>")
    assert census.finding("shadowed-variable", "eslint:x", "src/a.ts", 3, "run", "m")[
        "key"
    ] == ("shadowed-variable::src/a.ts::run")


def test_complexity_key_is_file_fn_at_line():
    f = census.finding(
        census.COMPLEXITY,
        "eslint:sonarjs/cognitive-complexity",
        "src/a.ts",
        40,
        "run",
        "m",
    )
    assert f["key"] == "src/a.ts::run@40"
    assert (
        census.finding(census.COMPLEXITY, "eslint:x", "src/a.ts", 9, None, "m")["key"]
        == "src/a.ts::(anonymous)@9"
    )


def test_symbol_resolves_to_innermost_named_function():
    msgs = [
        {
            "ruleId": "max-lines-per-function",
            "line": 1,
            "column": 1,
            "message": "Function 'outer' has too many lines (10). Maximum allowed is 0.",
        },
        {
            "ruleId": "max-lines-per-function",
            "line": 3,
            "column": 5,
            "message": "Arrow function has too many lines (3). Maximum allowed is 0.",
        },
        {
            "ruleId": "@typescript-eslint/no-shadow",
            "line": 4,
            "column": 9,
            "message": "shadow",
        },
        {
            "ruleId": "@typescript-eslint/no-shadow",
            "line": 12,
            "column": 1,
            "message": "shadow",
        },
    ]
    found = census.eslint_findings(
        Path("/r"), [{"filePath": "/r/src/a.ts", "messages": msgs}], census.Counter()
    )
    assert [f["key"] for f in found] == [
        "shadowed-variable::src/a.ts::outer",
        "shadowed-variable::src/a.ts::<module>",
    ]


def test_const_arrow_takes_its_declared_name(tmp_path):
    (tmp_path / "a.ts").write_text(
        "const v = 1;\nconst mark = (v: string): string => v;\n"
    )
    msgs = [
        {
            "ruleId": "max-lines-per-function",
            "line": 2,
            "column": 34,
            "message": "Arrow function has too many lines (1). Maximum allowed is 0.",
        },
        {
            "ruleId": "@typescript-eslint/no-shadow",
            "line": 2,
            "column": 15,
            "message": "s",
        },
    ]
    found = census.eslint_findings(
        tmp_path,
        [{"filePath": str(tmp_path / "a.ts"), "messages": msgs}],
        census.Counter(),
    )
    assert [f["key"] for f in found] == ["shadowed-variable::a.ts::mark"]


def test_delta_empty_for_identical_censuses():
    fs = [
        census.finding("shadowed-variable", "eslint:x", "src/a.ts", 3, "run", "m")
    ] * 2
    d = census.delta(doc(fs), doc(list(fs)))
    assert d["keys"] == {}
    assert d["classes"] == {"shadowed-variable": {"old": 2, "new": 2, "d": 0}}


def test_delta_counts_per_key_and_ignores_line_moves():
    a = census.finding("shadowed-variable", "eslint:x", "src/a.ts", 3, "run", "m")
    moved = census.finding("shadowed-variable", "eslint:x", "src/a.ts", 30, "run", "m")
    new = census.finding(
        "unused-exports-files", "knip:exports", "src/b.ts", 1, "dead", "m"
    )
    d = census.delta(doc([a]), doc([moved, moved, new]))
    assert d["keys"] == {
        "shadowed-variable::src/a.ts::run": {"old": 1, "new": 2, "d": 1},
        "unused-exports-files::src/b.ts::dead": {"old": 0, "new": 1, "d": 1},
    }
    assert d["classes"]["unused-exports-files"] == {"old": 0, "new": 1, "d": 1}


def test_delta_excludes_adapter_skipped_in_either_run():
    a = census.finding(
        "unused-exports-files", "knip:exports", "src/b.ts", 1, "dead", "m"
    )
    d = census.delta(doc([a]), doc([], adapters=("eslint",)))
    assert d["keys"] == {} and d["incomparable_adapters"] == ["knip"]


def test_delta_sums_aggregate_count_rows():
    """type-escape / ui-slop rows stand for `count` sites: the ratchet moves when the count does."""
    old = census.finding(
        "type-escape", "astgrep:t", "src/a.ts", None, None, "m", count=5
    )
    new = census.finding(
        "type-escape", "astgrep:t", "src/a.ts", None, None, "m", count=7
    )
    d = census.delta(doc([old], ("astgrep",)), doc([new], ("astgrep",)))
    assert d["keys"] == {
        "type-escape::src/a.ts::<module>": {"old": 5, "new": 7, "d": 2}
    }


def test_every_mapped_class_has_a_catalog_row_with_the_same_tier():
    catalog = (HERE.parent.parent / "references" / "catalog.md").read_text()
    rows = {
        m.group(1): int(m.group(2))
        for m in re.finditer(
            r"^\| ([a-z][a-z0-9.-]*) \| (\d) \|", catalog, re.MULTILINE
        )
    }
    mapped = (
        set(census.ESLINT_CLASS.values())
        | set(census.KNIP_CLASS.values())
        | set(census.TIER)
    )
    assert mapped - set(rows) == set()
    assert {
        c: (census.TIER[c], rows[c]) for c in mapped if census.TIER[c] != rows[c]
    } == {}
    assert census.GAP_CLASSES == {}
