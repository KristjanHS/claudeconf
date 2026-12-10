"""D.2b1 TS adapters: recorded tool output -> findings, each with a clean input that must stay empty."""

import importlib
import sys
from collections import Counter
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

census = importlib.import_module("census")
cycle_breakers = importlib.import_module("cycle_breakers")

FIXTURE = HERE / "fixtures" / "tsfx"
REPO = Path("/r")


def dep(resolved, *types):
    return {"resolved": resolved, "dependencyTypes": list(types) or ["local", "import"]}


def dc_of(b_to_a_types, violations):
    return {
        "modules": [
            {"source": "src/a.ts", "dependencies": [dep("src/b.ts")]},
            {"source": "src/b.ts", "dependencies": [dep("src/a.ts", *b_to_a_types)]},
        ],
        "summary": {"violations": violations},
    }


CYCLE = {
    "type": "cycle",
    "from": "src/a.ts",
    "to": "src/b.ts",
    "rule": {"name": "import-cycle", "severity": "error"},
    "cycle": [{"name": "src/b.ts"}, {"name": "src/a.ts"}],
}
TYPE_ONLY = {**CYCLE, "rule": {"name": "import-cycle-type-only", "severity": "info"}}


def test_cycle_breakers_cuts_runtime_cycles_and_ignores_type_only_edges():
    assert cycle_breakers.breakers(dc_of((), [])) == [
        {"scc": ["src/a.ts", "src/b.ts"], "cut": [("src/b.ts", "src/a.ts")]}
    ]
    assert cycle_breakers.breakers(dc_of(("local", "type-only"), [])) == []


def test_depcruise_row_per_import_cycle_violation_with_its_cut():
    stats = Counter()
    found = census.depcruise_findings(dc_of((), [CYCLE, TYPE_ONLY]), stats)
    assert [(f["class"], f["key"]) for f in found] == [
        ("import-cycle", "import-cycle::src/a.ts::<module>")
    ]
    assert "proposed cut: src/b.ts → src/a.ts" in found[0]["msg"]
    assert stats["rule:import-cycle-type-only"] == 1
    clean = census.depcruise_findings(
        dc_of(("local", "type-only"), [TYPE_ONLY]), Counter()
    )
    assert clean == []


def sg(rule, file, start, end=None, text="x", line=0):
    return {
        "ruleId": rule,
        "file": file,
        "text": text,
        "range": {
            "byteOffset": {"start": start, "end": end or start + len(text)},
            "start": {"line": line},
        },
    }


def test_type_escape_is_one_counted_row_per_file_never_a_site_list():
    rows = [
        sg("type-escape-ts", "src/a.ts", 1, text="x as T"),
        sg("type-escape-ts", "src/a.ts", 9, text="y!"),
        sg("type-escape-ts", "src/b.ts", 1, text="z!"),
    ]
    found = census.astgrep_findings(rows, Counter(), Counter())
    assert [(f["file"], f["count"], f["line"]) for f in found] == [
        ("src/a.ts", 2, None),
        ("src/b.ts", 1, None),
    ]
    assert "(1 as, 1 !)" in found[0]["msg"]
    assert (
        census.astgrep_findings(
            [sg("io-loop-ctx-ts", "src/a.ts", 0, 50)], Counter(), Counter()
        )
        == []
    )


BATCHED = (
    'for (const part of chunk(ids)) {\n  await db.from("t").delete().in("id", part);\n}'
)
RETRY = "for (let attempt = 1; attempt <= N; attempt++) {\n  BODY\n}"
PLAIN = 'for (const at of new Set(xs)) {\n  await db.from("t").delete().eq("a", at);\n}'


def test_io_in_loop_reads_the_innermost_loop_for_exemptions():
    rows = [
        sg("io-loop-ctx-ts", "s.ts", 0, 100, BATCHED),
        sg("io-in-loop-ts", "s.ts", 40, text='db.from("t")', line=1),
        sg("io-loop-ctx-ts", "s.ts", 200, 700, RETRY),  # outer retry loop ...
        sg("io-loop-ctx-ts", "s.ts", 300, 400, PLAIN),  # ... around a plain inner loop
        sg("io-in-loop-ts", "s.ts", 340, text='db.from("t")', line=7),
    ]
    stats = Counter()
    found = census.astgrep_findings(rows, Counter(), stats)
    assert [(f["class"], f["line"]) for f in found] == [("io-in-loop", 8)]
    assert stats["io_exempt:batched-header"] == 1
    only_exempt = rows[:2] + [
        sg("io-loop-ctx-ts", "s.ts", 200, 300, RETRY),
        sg("io-in-loop-ts", "s.ts", 240, text="fetch(u)"),
    ]
    assert census.astgrep_findings(only_exempt, Counter(), Counter()) == []


def test_loop_exemption_classes():
    assert census.loop_exemption(BATCHED) == "batched-header"
    assert census.loop_exemption(RETRY) == "retry"
    assert census.loop_exemption("for (;;) {\n q.range(a, b);\n}") == "batched-body"
    assert (
        census.loop_exemption("for (;;) {\n page = f(); if (!page) break;\n}")
        == "paginated"
    )
    assert (
        census.loop_exemption(
            "for (const m of ms) {\n if (!ok) continue;\n return r;\n}"
        )
        == "first-success"
    )
    assert census.loop_exemption(PLAIN) is None


def test_barrel_and_const_flag_rows():
    rows = [
        sg("barrel.pure", "src/fd.ts", 0),
        sg("const-bool-flag-ts", "src/v.ts", 5, text="V_ENABLED = true", line=80),
    ]
    found = census.astgrep_findings(rows, Counter({"src/fd.ts": 106}), Counter())
    assert [(f["class"], f["symbol"], f["line"]) for f in found] == [
        ("barrel-files", "<module>", 1),
        ("dead-branches.const-flag", "V_ENABLED", 81),
    ]
    assert (
        "pure re-export barrel" in found[0]["msg"]
        and "106 importers" in found[0]["msg"]
    )
    assert census.astgrep_findings([], Counter(), Counter()) == []


def rec(kind, file, name, exempt=()):
    return {
        "kind": kind,
        "file": file,
        "line": 3,
        "name": name,
        "exempt": list(exempt),
        "evidence": {"callSites": 2, "default": "3"},
    }


def test_tsprobe_ranks_only_live_param_never_passed():
    stats = Counter()
    records = [
        rec("param-never-passed", "scripts/probe-x.ts", "f(#0{a,b})"),
        rec("param-never-passed", "api/h.ts", "handle(opts)", ["dynamic-import"]),
        rec("pass-through", "src/w.ts", "w", ["adds-default"]),
        rec("option-never-passed", "src/o.ts", "o(opts.x)"),
    ]
    found = census.tsprobe_findings(records, stats)
    assert [(f["key"], "rank below src/" in f["msg"]) for f in found] == [
        ("unused-knobs::scripts/probe-x.ts::f(#0{a,b})", True)
    ]
    assert stats["exempt:dynamic-import"] == 1
    assert stats["context:pass-through:exempt"] == 1
    assert census.tsprobe_findings(records[1:], Counter()) == []


TSC_OUT = """src/a.ts(4,9): error TS6133: 'unused' is declared but its value is never read.
src/b.ts(1,6): error TS6196: 'Shape' is declared but never used.
src/c.ts(9,3): error TS2322: Type 'string' is not assignable to type 'number'.
"""


def test_tsc_maps_only_unused_diagnostics():
    stats = Counter()
    found = census.tsc_findings(REPO, TSC_OUT, stats)
    assert [(f["key"], f["line"], f["tool"]) for f in found] == [
        ("unused-locals-params::src/a.ts::unused", 4, "tsc:TS6133"),
        ("unused-locals-params::src/b.ts::Shape", 1, "tsc:TS6196"),
    ]
    assert stats["other_diagnostics"] == 1
    assert census.tsc_findings(REPO, TSC_OUT.splitlines()[2], Counter()) == []


def warn(value, prop, line=1):
    return {
        "line": line,
        "rule": census.STRICT_RULE,
        "text": f'Expected variable, function or keyword for "{value}" of "{prop}" ({census.STRICT_RULE})',
    }


def test_stylelint_histogram_and_colour_token_rows():
    results = [
        {
            "source": "/r/public/s.css",
            "warnings": [
                warn("12px", "font-size"),
                warn("12px", "font-size"),
                warn("0.7rem", "font-size"),
                warn("#14171a", "color"),
            ],
        }
    ]
    tokens = census.css_tokens([":root { --bg: #14171A; --radius: 12px; }"])
    stats = {}
    found = census.stylelint_findings(REPO, results, tokens, stats)
    assert [(f["symbol"], f.get("count")) for f in found] == [
        ("color", 1),
        ("color=#14171a", 1),
        ("font-size", 3),
    ]
    assert "--bg" in found[1]["msg"]
    assert stats["distinct"] == {"color": 1, "font-size": 2}
    assert (
        census.stylelint_findings(
            REPO, [{"source": "/r/public/s.css", "warnings": []}], tokens, {}
        )
        == []
    )


def test_legacy_tag_mirrors_eslint_suppression_counts():
    rid = "@typescript-eslint/no-unnecessary-condition"

    def rows():
        return [
            census.finding(
                "misplaced-defensiveness", f"eslint:{rid}", "src/a.ts", n, None, "m"
            )
            for n in (1, 2)
        ]

    raw = Counter({("src/a.ts", rid): 2})
    within = rows()
    assert census.tag_legacy(within, raw, {"src/a.ts": {rid: {"count": 2}}}) == 2
    assert all(f["legacy"] for f in within)
    exceeded = rows()
    assert census.tag_legacy(exceeded, raw, {"src/a.ts": {rid: {"count": 1}}}) == 0
    assert not any("legacy" in f for f in exceeded)


def tool_cache():
    cache = census.CACHE_ROOT / f"tools-{census.lock_hash()}"
    if not (cache / ".ok").exists():
        pytest.skip(f"tool cache not provisioned: {cache}")
    return cache


def test_bundled_astgrep_rules_fire_on_the_fixture(tmp_path):
    found, stats = census.adapter_astgrep(
        {"repo": FIXTURE, "tmp": tmp_path, "tools": tool_cache()}
    )
    got = sorted((f["class"], f["file"], f.get("count") or f["symbol"]) for f in found)
    assert got == [
        ("barrel-files", "src/barrel.ts", "<module>"),
        ("dead-branches.const-flag", "src/main.ts", "FEATURE_ENABLED"),
        ("dead-branches.const-flag", "src/view.tsx", "DARK_MODE"),
        ("io-in-loop", "src/main.ts", 'db.from("t")'),
        ("param-sprawl", "src/view.tsx", 2),
        ("repo-helper-reimplementation", "src/knobs.ts", 2),
        ("type-escape", "src/main.ts", 2),
        ("type-escape", "src/view.tsx", 1),
    ]
    assert stats["io_exempt:batched-header"] == 1


def test_tsprobe_fixes_on_the_fixture(tmp_path):
    found, stats = census.adapter_tsprobe(
        {"repo": FIXTURE, "tmp": tmp_path, "tools": tool_cache()}
    )
    assert sorted(f["symbol"] for f in found) == [
        "load(retries)",
        "render(#0{title,width})",
    ]
    assert (
        stats["exempt:dynamic-import"] == 1
    )  # handle(opts): reached via `await import("./dyn.js")`
    assert stats["exempt:test-code"] == 1  # mk(n) in x.test-helpers.ts
