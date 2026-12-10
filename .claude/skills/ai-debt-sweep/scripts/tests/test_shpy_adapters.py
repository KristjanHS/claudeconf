"""D.2c shell + Python adapters: recorded tool output -> findings, each with a clean input that must stay empty."""

import importlib
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

census = importlib.import_module("census")


def sc(code, line, msg="m", file="/r/a.sh"):
    return {"file": file, "line": line, "code": code, "message": msg}


def test_shellcheck_keeps_masked_returns_in_decision_context_only(tmp_path):
    (tmp_path / "a.sh").write_text(
        'if [[ "$(git rev-parse HEAD)" ]]; then :; fi\necho "$(date | tr a b)"\nx=`pwd`\n'
    )
    comments = [
        sc(2312, 1, file=str(tmp_path / "a.sh")),
        sc(2312, 2, file=str(tmp_path / "a.sh")),
        sc(2006, 3, file=str(tmp_path / "a.sh")),
        sc(2154, 3, "FOO is referenced but not assigned.", file=str(tmp_path / "a.sh")),
    ]
    stats = Counter()
    found = census.shellcheck_findings(tmp_path, comments, stats)
    assert [(f["class"], f["line"], f["symbol"]) for f in found] == [
        ("swallowed-exception", 1, "<module>"),
        ("legacy-idioms", 3, "<module>"),
        ("hallucinated-internal-symbol", 3, "FOO"),
    ]
    assert stats["exempt_sc2312_context"] == 1
    assert census.shellcheck_findings(tmp_path, comments[1:2], Counter()) == []


def rec(fn, cog, line=1):
    return {
        "file": "a.sh",
        "fn": fn,
        "line": line,
        "loc": 9,
        "max_nesting": 2,
        "ccn": 4,
        "cognitive": cog,
    }


def test_sh_metrics_bands_and_main_watermark_key():
    found = census.sh_metric_findings(
        [rec("<main>", 30), rec("f", 20, 7), rec("g", 15, 9)], Counter()
    )
    assert [(f["key"], f.get("judge", False)) for f in found] == [
        ("a.sh::<main>@1", False),
        ("a.sh::f@7", True),
    ]
    assert census.sh_metric_findings([rec("g", 15)], Counter()) == []


@pytest.mark.skipif(not shutil.which("uvx"), reason="uvx not on PATH")
def test_sh_fn_metrics_scores_top_level_code_as_main(tmp_path):
    (tmp_path / "a.sh").write_text(
        "f() {\n  if a; then\n    if b; then :; fi\n  fi\n}\n"
        "for x in 1 2; do\n  if c && d; then :; fi\ndone\n"
    )
    r = subprocess.run(
        [
            "uvx",
            "-q",
            *census.SH_METRICS,
            "python",
            "-I",
            str(HERE.parent / "sh_fn_metrics.py"),
            "a.sh",
        ],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=True,
    )
    got = {x["fn"]: x["cognitive"] for x in census.json.loads(r.stdout)}
    assert got == {
        "f": 3,
        "<main>": 4,
    }  # f: if(1) + nested if(2); main: for(1) + nested if(2) + && run(1)


def test_bats_unchecked_run_is_a_test_smell(tmp_path):
    (tmp_path / "t.bats").write_text('@test "runs" {\n  run foo\n  echo done\n}\n')
    hits = census.bats_smells.scan(tmp_path / "t.bats")
    assert [
        (f["class"], f["symbol"], f["line"])
        for f in census.bats_findings(tmp_path, hits)
    ] == [("test-smells", "runs", 2)]
    (tmp_path / "t.bats").write_text(
        '@test "runs" {\n  run foo\n  [ "$status" -eq 0 ]\n}\n'
    )
    assert census.bats_smells.scan(tmp_path / "t.bats") == []


def test_shfmt_runs_only_under_an_editorconfig_shell_section(tmp_path):
    assert not census.shfmt_config(tmp_path)
    (tmp_path / ".editorconfig").write_text("[*.py]\nindent_size = 4\n")
    assert not census.shfmt_config(tmp_path)
    (tmp_path / ".editorconfig").write_text("[*.sh]\nindent_size = 2\n")
    assert census.shfmt_config(tmp_path)


def test_file_sets_skip_fixtures_docs_and_vendored_skills(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    files = {
        "bin/tool": "#!/usr/bin/env bash\n:\n",
        "bin/notes": "plain text\n",
        "run.sh": ":\n",
        "docs/x.sh": ":\n",
        "t/fixtures/b.sh": ":\n",
        "skills/v/SKILL.md": "---\nname: v\nlicense: MIT\n---\n",
        "skills/v/s.sh": ":\n",
        "skills/own/SKILL.md": "---\nname: own\n---\n",
        "skills/own/s.sh": ":\n",
    }
    for p, text in files.items():
        (tmp_path / p).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / p).write_text(text)
    assert sorted(census.sh_files(tmp_path)) == [
        "bin/tool",
        "run.sh",
        "skills/own/s.sh",
    ]


def ruff_diag(code, line, msg="m", file="/r/a.py", noqa_row=None):
    return {
        "filename": file,
        "code": code,
        "message": msg,
        "location": {"row": line},
        "noqa_row": noqa_row or line,
    }


def test_ruff_class_prefixes_stop_at_the_family_boundary():
    got = {
        c: census.ruff_class(c)
        for c in ("A001", "ANN401", "ARG002", "UP035", "UP006", "ASYNC210", "DOC201")
    }
    assert got == {
        "A001": "shadowed-variable",
        "ANN401": None,
        "ARG002": "unused-locals-params",
        "UP035": "deprecated-api",
        "UP006": "legacy-idioms",
        "ASYNC210": "concurrency-correctness",
        "DOC201": None,
    }


def test_ruff_rows_counted_silenced_judged_and_ccn_column(tmp_path):
    (tmp_path / "a.py").write_text(
        "try:\n    x()\nexcept Exception:  # noqa: BLE001\n    pass\ny = 42\n"
    )
    f = str(tmp_path / "a.py")
    diags = [
        ruff_diag("BLE001", 3, file=f),
        ruff_diag("G004", 1, file=f),
        ruff_diag("G004", 2, file=f),
        ruff_diag("PLR2004", 5, file=f),
        ruff_diag("C901", 1, "`run` is too complex (7 > 0)", file=f),
        ruff_diag("DOC201", 1, file=f),
    ]
    stats = Counter()
    found, ccn = census.ruff_findings(tmp_path, diags, stats)
    assert [
        (r["class"], r.get("silenced"), r.get("judge"), r.get("count")) for r in found
    ] == [
        ("swallowed-exception", True, None, None),
        ("magic-literals", None, True, None),
        ("overlogging", None, None, 2),
    ]
    assert ccn == {("a.py", 1): 7} and stats["unmapped"] == 1
    assert census.ruff_findings(tmp_path, diags[4:], Counter())[0] == []


def test_complexipy_joins_def_lines_and_ccn(tmp_path):
    (tmp_path / "a.py").write_text(
        "class C:\n    def m(self):\n        pass\n\ndef m():\n    pass\n"
    )
    rows = [
        {"path": "a.py", "function_name": "C::m", "complexity": 30},
        {"path": "a.py", "function_name": "m", "complexity": 18},
        {"path": "a.py", "function_name": "m", "complexity": 15},
    ]
    found = census.complexipy_findings(tmp_path, rows, {("a.py", 2): 9}, Counter())
    assert [
        (f["key"], f.get("judge", False), f["msg"].endswith("ccn 9")) for f in found
    ] == [
        ("a.py::C::m@2", False, True),
        ("a.py::m@5", True, False),
    ]
    assert census.complexipy_findings(tmp_path, rows[2:], {}, Counter()) == []


def test_simplifier_rows_are_judge_feed_and_scoped():
    cats = {
        "complexity": [
            {
                "file": "/r/a.py",
                "line": 3,
                "name": "f",
                "issue_type": "cyclomatic_complexity",
            }
        ],
        "overengineering": [
            {"file": "/r/a.py", "line": 9, "name": "w", "issue_type": "thin_wrapper"}
        ],
        "duplicates": [
            {
                "occurrences": [
                    {"file": "/r/a.py", "line": 1, "name": "for at line 1"},
                    {"file": "/r/b.py", "line": 4},
                ]
            }
        ],
        "code_smells": [
            {"file": "/r/vendor/x.py", "line": 1, "smell_type": "magic_number"}
        ],
    }
    stats = Counter()
    found = census.simplifier_findings(Path("/r"), cats, {"a.py", "b.py"}, stats)
    assert [(f["class"], f["key"], f["judge"]) for f in found] == [
        ("py.complexity", "py.complexity::a.py::f", True),
        ("needless-indirection", "needless-indirection::a.py::w", True),
        ("copy-paste-clones", "copy-paste-clones::a.py::~b.py", True),
    ]
    assert stats["out_of_scope"] == 1
    assert census.simplifier_findings(Path("/r"), cats, {"c.py"}, Counter()) == []


def test_pyprobe_ranks_only_live_param_never_passed():
    recs = [
        {
            "kind": "param-never-passed",
            "file": "a.py",
            "line": 3,
            "name": "f(x)",
            "exempt": [],
            "evidence": {},
        },
        {
            "kind": "param-never-passed",
            "file": "a.py",
            "line": 9,
            "name": "g(y)",
            "exempt": ["test-code"],
        },
        {"kind": "pass-through", "file": "a.py", "line": 12, "name": "h", "exempt": []},
    ]
    stats = Counter()
    assert [f["symbol"] for f in census.pyprobe_findings(recs, {"a.py"}, stats)] == [
        "f(x)"
    ]
    assert stats["context:pass-through"] == 1
    assert census.pyprobe_findings(recs[1:], {"a.py"}, Counter()) == []


def test_py_test_smells_flag_an_oracle_free_test(tmp_path):
    (tmp_path / "test_a.py").write_text("def test_x():\n    run()\n")
    hits = census.py_test_smells.scan_file(tmp_path / "test_a.py")
    assert [
        (f["class"], f["symbol"]) for f in census.pytest_smell_findings(tmp_path, hits)
    ] == [("test-smells", "test_x")]
    (tmp_path / "test_a.py").write_text("def test_x():\n    assert run() == 1\n")
    assert census.py_test_smells.scan_file(tmp_path / "test_a.py") == []


def test_vulture_text_rows_split_dead_branches():
    text = (
        "a.py:3: unused function 'old' (60% confidence)\n"
        "a.py:9: unreachable code after 'return' (100% confidence)\n"
    )
    found = census.vulture_findings(Path("/r"), text, Counter())
    assert [(f["class"], f["symbol"]) for f in found] == [
        ("unused-exports-files", "old"),
        ("dead-branches", "return"),
    ]
    assert census.vulture_findings(Path("/r"), "", Counter()) == []


def test_cite_skips_bare_auto_memory_basenames():
    deleted = {"memory/project_state.md", "docs/plans/old.md"}
    doc = "See `project_state.md` and `MEMORY.md`.\nSee `old.md`.\n"
    rows = census.cite_findings(
        {"README.md": doc}, {"README.md"}, deleted, {}, Counter()
    )
    assert [(r[1], r[2]) for r in rows] == [(2, "old.md")]
