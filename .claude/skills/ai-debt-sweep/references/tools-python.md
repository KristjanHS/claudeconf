# Tools — Python

Python tools run via `uvx tool==ver` (pinned); ast-grep and jscpd from `$T` = `~/.cache/ai-debt-sweep/tools-<lockhash>/node_modules/.bin`.
Missing tool → skipped-adapter row, never a silent 0. Every command runs from the target repo root.
Project env (basedpyright, deptry): `.venv` / `venv` / `$VIRTUAL_ENV` only when inside the target repo, else `uv venv` + `uv pip install --no-build -r <tmp deps-only copy>` (`-e`/local-path lines dropped; `dynamic` deps → skip) into `~/.cache/ai-debt-sweep/pyenv-<dephash>/` under a `flock` (network once).

`B*` / `C-B*` = study tags (legend: [catalog.md](catalog.md)); shipped probes live in `<skill>/scripts/`, "not shipped" rows have none.
**No Python row was smoked on crash-dash** (it has 2 stray `.py`); verdict = B ADOPT, precision unmeasured (no seeded Python fixture yet).

## ruff@0.17.4 — one census pass

`uvx ruff@0.17.4 check <paths> --isolated --ignore-noqa --preview --output-format json --no-cache --select <codes>`
(`--ignore-noqa`: a `# noqa` hid a bare except in B1; report `noqa_row` hits as the suppressed-in-project column.)

| Codes | Class | Source |
|---|---|---|
| `S110 S112 BLE001 E722 TRY203` | swallowed-exception | B1 |
| `F821 F811 F822 F823` | hallucinated-internal-symbol | B1 |
| `ASYNC2 RUF006` | concurrency-correctness | B1 |
| `DTZ` | clock-tz-handling | B1, B7 |
| `F401 F841 ARG RUF059 B007` | unused-locals-params | B3 |
| `T100 T203 ERA001` | debug-leftovers | B3 |
| `C901` + `--config 'lint.mccabe.max-complexity=0'` | ccn column only, never ranked | B4a |
| `FURB SIM110 PERF401 SIM115 C4 PIE` | stdlib-reinvention, inefficient-logic | B2, B7 |
| `PLR2004` | magic-literals (LLM-judge hint list, as TS) | B2 |
| `A PLW2901 PLR1704` | shadowed-variable | B6 |
| `UP` | legacy-idioms, deprecated-api (UP017 1/1 in C-B6) | B6, B7 |
| `G LOG FIX TD` | overlogging, agent-satd (density metric only) | B6 |
| `DOC202 DOC403 DOC502` (extraneous sections; missing-section `DOC201`/`DOC501` = 100% noise) | comment-drift | B6 |
| `SLF001` | protected-member-access | B4d |
| `PT PGH004 RUF100` | test-smells, check-weakening | B5 |

Fixers: `--fix` safe edits only (`RET505 PLR5501 SIM102 SIM103 RET504 SIM110 …`, B4c); `--unsafe-fixes` only behind an explicit Rulings-table entry.
`ruff format --check --output-format json` runs only when the project has a formatter config (C-B6).

## Detectors

| Tool@pin | Census invocation | Exemptions / filters | Verdict | Class |
|---|---|---|---|---|
| complexipy@8.3.0 | `uvx complexipy==8.3.0 <paths> -C no -q --output-format json --output cpx.json` (exit 1 = a fn over T, not an error) | JSON has no lines: census joins `(path, Class::method)` to def lines from the file's own AST; T=15, bands as TS | B4a ADOPT (top pick) | cognitive-complexity |
| complexipy guard | `complexipy-snapshot.json` watermark + `--diff <ref>` | ask-hook on snapshot writes and `--snapshot-create` | B4a ADOPT | cognitive-complexity (guard) |
| complexipy hints | `--suggest-refactors --output-format json` → `refactor_plans[]` | plan fix hints only | B4a ADOPT | cognitive-complexity |
| basedpyright@1.40.2 | `uvx --from basedpyright==1.40.2 basedpyright --outputjson -p <tmp cfg> --pythonpath <env python>` (cfg: `typeCheckingMode: off` + the listed rules) | rules: `reportUnnecessary{IsInstance,Comparison,Cast,Contains}`, `reportUnreachable`, `reportUnusedCoroutine`, `reportDeprecated`, `reportCallInDefaultInitializer` (wall-clock reads only), `reportAttributeAccessIssue` (`unknown import symbol` only); `Any`/`cast` counted by ast-grep, typing aliases by ruff `UP` | B1, B7 ADOPT | misplaced-defensiveness, dead-branches, hallucinated-internal-symbol, concurrency-correctness, clock-tz-handling, deprecated-api |
| vulture@2.16 | `uvx vulture==2.16 <paths> --min-confidence 80` (text, regex-parse) | FP on `getattr`, string registries, framework entry points | B3 ADOPT (100% at 80) | unused-exports-files, dead-branches |
| deptry@0.25.1 | `uvx deptry==0.25.1 . --json-output <tmp>` `--extend-exclude` census scope, env site-packages via a PYTHONPATH `sitecustomize` `addsitedir` (after deptry's own deps; no `--python-path`) | DEP001/003 → undeclared-import; DEP002/005 → unused-deps | B3, B7 ADOPT | unused-deps, undeclared-import |
| ast-grep Python rules | `astgrep-py` adapter: `$T/ast-grep scan -c tools/sgconfig.yml --json=stream <py files>` | rules: `tools/rules/*-py.yml` (B1 except-literal-return + type-escape, B3 const-flag, B7 io-in-loop + unbounded-select + list-membership, B4a flag-call); flag calls in test files exempt; B1 clock-default → basedpyright, env-read not ported | B ADOPT | swallowed-exception, type-escape (count ratchet), dead-branches.const-flag, io-in-loop, unbounded-fetch, inefficient-logic, param-sprawl |
| `py_abstraction_probe.py` | `python3 -I <skill>/scripts/py_abstraction_probe.py <root>` | rank param-never-passed only; other kinds → judge context, as TS (C-B4b) | B4b ADOPT single-impl, middle-man, static-only, knobs; TRIAL pass-through, factory, registry | unused-knobs, speculative-generality, needless-indirection, class-as-namespace |
| `py_test_smells.py` | `python3 -I <skill>/scripts/py_test_smells.py <test paths>` | preflight subtracts existing test guards (C-B5) | B5 ADOPT (6/6 seeds) | test-smells, interaction-only-tests, weak-oracle |
| grimp@3.19 | `uvx --with grimp==3.19 python -I <skill>/scripts/grimp_census.py <pkg> <src_root>` per root: `[tool.importlinter] root_packages`, else `__init__.py` dirs at root / `src/` | cycles seen per package's direct children only | B4d ADOPT | import-cycle, protected-member-access, layering-violation |
| import-linter@2.16 | `uvx --from import-linter==2.16 lint-imports` (text only, no JSON) | guard only | B4d ADOPT (guard) | import-cycle, layering-violation |
| python-simplifier analyzers | census `simplifier` adapter runs each analyzer (never by hand) | per analyzer: `analyze_complexity.py`, `find_overengineering.py`, `find_dead_code.py --min-confidence 80`, `find_duplicates.py --min-lines 5`, `find_unpythonic.py`, `find_code_smells.py`, `find_coupling_issues.py`, each `--format json`; LLM-judge feed, never auto-tier | unmeasured | needless-abstraction, dead code, duplication, stdlib-reinvention, coupling |

## Refactor engines (refactor gate: plan-template.md)

| Engine@pin | Invocation | Hazard / rule | Source |
|---|---|---|---|
| rope@1.15.2 | `uvx --with rope==1.15.2 python` driving `rope.refactor.{inline,extract,move}` on `<root>` (preview `get_changes()` before `do()`) | inline / extract / move rewrite every importer | B4c |
| rope@1.15.2 InlineMethod | `uvx --with rope==1.15.2 python` driving `rope.refactor.inline` (`InlineMethod` / `InlineParameter`) | adds an absolute private-name import | B4b |
| libcst@1.9.0 | `uvx --with libcst==1.9.0 python` with a transformer inlining `<param>`'s constant into `<func>` | nested same-type f-string quotes need Python ≥3.12: gate on the project's min Python | B4b |
| complexipy `--fix` | `uvx complexipy==8.3.0 <paths> --fix` | guard clauses / extract predicate / collapsible if; syntactic, run the suite after | B4a |
| gate | targeted pytest + an old-vs-new differential (as TS `zz_old.ts`, `tools-typescript.md`) + `removed_guards.py` (`tools-multi.md`) | no mutation runs | B4c |
| gate (pure, type-hinted fns) | `uvx --from crosshair-tool==0.0.113 crosshair diffbehavior old.f new.f` | symbolic, not mutation | B4c |

Same engine rules as TS: the LLM names the refactoring, the engine applies it; never extract a short-circuit operand or inline into a loop/callback (C-B4c).

## DROP

- DROP: radon, xenon, wily — stale (2023–24) (B4a)
- DROP: mutmut — mutation runs barred (SKILL.md §Never) (B4c)
- DROP: pydeps — grimp covers it (B4d)
- DROP: ruff `N806` per-site — 0/8 (math matrices) (C-B6)
- DROP: ruff `T201` per-site — 0/15 (CLI stdout) (C-B6)
