# Debt-class catalog

Study tags (`src` column; `(B…)` / `(C-B…)` in `tools-*.md` and code comments): B1 silent-failure/defensive code ·
B2 duplication/reuse · B3 dead code/residue · B4a complexity metrics · B4b needless abstraction · B4c complexity fixes ·
B4d structure · B5 test trust · B6 docs hygiene · B7 deps/perf/security. `C-B*` = the same family measured on one real
TypeScript app (crash-dash, public). The per-family studies are not published; tags are labels only. The public
AI-debt taxonomy page uses its own, unrelated section numbering.

Tiers (rank order): 1 security · 2 silent failure (+ deprecated API, perf) · 3 test trust · 4 types · 5 structure
(+ complexity) · 6 duplication · 7 dead code (+ deps) · 8 hygiene · 9 docs.

Policy: `autofix` (safe-labelled fixer, autofix gate) · `engine` (LLM names the op, engine applies it, refactor
gate in [plan-template.md](plan-template.md)) · `judge+ask` (LLM judge + one SKILL.md §5 rulings ask per class) · `judge→fix` (comment/doc only, no ask) · `report-only` ·
`hand-off`. Guard shapes → [guards.md](guards.md); invocations + full exemptions → `tools-*.md`. `src` = study tag (legend above).

| class | tier | detect | policy | guard | src |
|---|---|---|---|---|---|
| hardcoded-secret | 1 | gitleaks `dir`, census config `[extend] path=<repo>/.gitleaks.toml` + non-capturing Supabase JWT rule; also `dist/` when built; gitignored `.env*`, `.vercel/` unranked | hand-off → security review | owned by the security review | C-B7 |
| supabase-rls-client-secrets | 1 | `rls_static.py` (not shipped: census not-built row) + the gitleaks Supabase key rule | hand-off → security review | owned by the security review | C-B7 |
| redos-untrusted-input | 1 | `regexp/no-super-linear-backtracking` on non-test prod paths + LLM judge: untrusted-input reach | hand-off, one row per reachable site | lint-rule promotion (non-test prod paths) | C-B7 |
| misplaced-defensiveness | 2 | `@typescript-eslint/no-unnecessary-condition` (also C-B3's dead nullish branches) minus: msg ``since `<lit> <op> <lit>` ``, `let` assigned in a nested fn, `if (!(CONST…)) throw` asserts, TS-compiler `.parent` walks; judge: untyped-JSON booleans, callback-mutated vars, cross-runtime `?.()`; py: basedpyright `reportUnnecessary{IsInstance,Comparison,Cast,Contains}` | judge+ask; never bulk-apply | count ratchet | C-B1, C-B3, C-B4c |
| swallowed-exception | 2 | ruff `S110 S112 BLE001 E722 TRY203`; shellcheck SC2312 in decision context only (test, assignment, `< <(…)`); py: ast-grep `except-literal-return-py` (same-line ruff hit wins) | judge+ask | lint-rule promotion | B1, C-B1 |
| hallucinated-internal-symbol | 2 | ruff `F821 F811 F822 F823`; shellcheck SC2154; py: basedpyright `reportAttributeAccessIssue` (`unknown import symbol` only) | judge+ask | lint-rule promotion | B1, C-B1 |
| clock-tz-handling | 2 | ruff `DTZ`; py: basedpyright `reportCallInDefaultInitializer` (wall-clock defaults only) | judge+ask | lint-rule promotion | B1, B7 |
| inefficient-logic | 2 | ruff `PERF401 SIM115 C4 PIE`; py: ast-grep `list-membership-in-loop-py` | judge+ask | lint-rule promotion | B7 |
| dead-branches | 2 | core `no-unreachable`, `no-constant-condition`, `no-constant-binary-expression`, sonarjs `no-gratuitous-expressions` (census ESLint pass); 0 on swept repos, fixture fires; py: vulture `unreachable`/`unsatisfiable`, basedpyright `reportUnreachable` | judge+ask | lint-rule promotion | C-B3 |
| concurrency-correctness | 2 | `@typescript-eslint/no-floating-promises`, `no-misused-promises` (census ESLint pass); true zero where the project gates them; py: ruff `ASYNC2 RUF006`, basedpyright `reportUnusedCoroutine` | judge+ask | lint-rule promotion | C-B1 |
| deprecated-api | 2 | `@typescript-eslint/no-deprecated`; py: ruff `UP005 UP017 UP019 UP026 UP035`, basedpyright `reportDeprecated` | judge+ask | lint-rule promotion | C-B7 |
| io-in-loop | 2 | ast-grep `io-in-loop-ts` (+ `JavaScript` twin), receiver `^(this\.)?(client\|supabase\|admin!?\|db\|sb)$`; skip `chunk(…)` / `i += N\|*BATCH\|PAGE` headers, `.range(`/`.in(` bodies, retry loops; no tests, no archive; py: ast-grep `io-in-loop-py` | judge+ask | count ratchet | C-B7 |
| unbounded-fetch | 2 | ast-grep `unbounded-select-ts` minus truncation-sentinel reads, `.in(col, chunk)`, split-chain `.limit/.range` → LLM-judge hint list; py: ast-grep `unbounded-select-py` | report-only | — | C-B7 |
| check-weakening | 3 | `eslint-comments/require-description`; unused directives under the project's own config; `suppressedMessages` count; py: ruff `PGH004 RUF100` | judge+ask (describe or remove) | lint-rule promotion + count ratchet on suppressions | C-B5 |
| test-smells | 3 | ruff `PT`; `py_test_smells.py`; `bats_smells.py` v2; shellcheck SC2314/SC2315 on `*.bats`; preflight subtracts existing test guards | judge+ask | lint-rule promotion / probe count ratchet | B5, C-B5 |
| interaction-only-tests | 3 | `py_test_smells.py` mock-asserts-only | judge+ask | count ratchet | B5 |
| weak-oracle | 3 | `py_test_smells.py` sole-weak-assert | judge+ask | count ratchet | B5 |
| test-edits-in-refactor | 3 | no census; fakegreen@0.1.0 `--diff` on the slice diff, `--min-severity medium`, `.claude/` excluded | n/a | slice diff guard | C-B5 |
| type-escape | 4 | ast-grep `tools/rules/type-escape-ts.yml`: one row per file, `count` = `!` + `as`; per-site only `JSON.parse(…) as T` and untyped Supabase clients (`no-unsafe-assignment`); py: ast-grep `type-escape-py` (`Any` + `cast` + `type: ignore`), one counted row per file | report-only count; judge+ask on the two per-site targets | count ratchet per file, never a site list | C-B1 |
| redundant-type-assertion | 4 | `no-unnecessary-type-assertion`, `no-unnecessary-type-conversion`, `no-unnecessary-template-expression` | autofix → `tsc` + `fixUnusedIdentifiers`; revert a site on TS2322 | lint-rule promotion | C-B1, C-B4c |
| boolean-literal-compare | 4 | `no-unnecessary-boolean-literal-compare` | judge+ask (untyped-JSON `x === true` is deliberate) | lint-rule promotion | C-B1, C-B4c |
| cognitive-complexity | 5 | sonarjs `cognitive-complexity`: >25 ranked, 16–25 LLM judge; exempt `scripts/archive/**`, entry `scripts/**::main`; sh: `sh_fn_metrics.py` + one `<main>` record per file; py: complexipy@8.3.0 (>25 ranked, 16–25 `judge: true`) + ruff C901 ccn column | engine | complexity watermark `file::fn@line` | C-B4a, C-B4c |
| long-function-file | 5 | scc `--by-file -f json` file LOC (incl. shell), ranked by repo p90 + file cognitive total | engine (Move to file; no re-export shim) | complexity watermark (file cognitive total) | B4c |
| param-sprawl | 5 | ast-grep flag-call + census mode-flag aggregation (+ `JavaScript` rule) minus `expect(…)` / `.toBe*` callees and test-local helpers; aggregate by resolved definition; py: ast-grep `flag-call-py` (test files exempt) | judge+ask | count ratchet | C-B4a |
| unused-knobs | 5 | `ts-abstraction-probe` (ts-morph@28) param-never-passed + B4b exemptions (dynamic import, `test-helpers` TEST_RE); `scripts/probe-*` ranked below `src/`; same-shape siblings → one cluster; py: `py_abstraction_probe.py` param-never-passed | judge+ask | count ratchet | C-B4b |
| needless-indirection | 5 | `ts-abstraction-probe` pass-through strong minus `adds-default`, `narrows-arity` → LLM judge | report-only (<5 clusters); judge+ask ≥5 | count ratchet when fixed | C-B4b |
| speculative-generality | 5 | `ts-abstraction-probe` single-impl (exempt `port-with-test-fake`); guard-grade, 0 on swept repos | engine (Collapse Hierarchy) | lint-rule promotion / probe at 0 | C-B4b |
| class-as-namespace | 5 | unicorn `no-static-only-class`, `@typescript-eslint/no-extraneous-class` | engine (static members → module fns) | lint-rule promotion | C-B4b |
| speculative-type-gymnastics | 5 | `no-unnecessary-type-parameters`, `-type-arguments`, `-type-constraint` | engine; `.d.ts` diff empty for public types | lint-rule promotion | C-B4b |
| import-cycle | 5 | dependency-cruiser@18.7.2 `import-cycle` (read `summary.error`, not exit code; `-x` archive) + `cycle_breakers.py` cut; py: grimp `nominate_cycle_breakers` | engine (move along the cut) | tool gate (depcruise) or `import-x/no-cycle` with the TS resolver | C-B4d |
| protected-member-access | 5 | ruff `SLF001`; grimp private-module reach | judge+ask | lint-rule promotion | B4d |
| layering-violation | 5 | grimp io-in-core heuristic (core/domain/model/logic importing io/db/http or an IO lib) | judge+ask | tool gate (import-linter contract) | B4d |
| barrel-files | 5 | ast-grep `barrel.pure` / `barrel.impure` | autofix pure only (`no-barrel-files/prefer-source-imports` fixer); impure → judge+ask; runs before dead-code / cycle / move slices | count ratchet → 0 | C-B4d |
| copy-paste-clones | 6 | jscpd@5.4.2 one root `.` + `--ignore`, `--format typescript,javascript,css`, `--min-tokens 50`; drop import/export-only fragments + same-file pairs ≤3 lines apart | engine (Extract Function into an existing module) | tool gate: jscpd `--baseline-from-ref <BASE> --fail-on-new-clones 0` | C-B2 |
| repo-helper-reimplementation | 6 | module-scope same-name families (ast-grep `fn-top.yml`, entry names exempt); jscpd `--semantic` ≥0.85 on changed scope only; helper-exists + inline-copy probe; LLM judge | judge+ask | count ratchet (families) | C-B2, C-B4d |
| stdlib-reinvention | 6 | `prefer-string-starts-ends-with`, `prefer-find`, unicorn `prefer-array-find` / `prefer-includes`, e18e `prefer-object-has-own`; exempt `prefer-includes` on `some(v => v === undefined)` (sparse-array check); py: ruff `FURB SIM110`; sh: shellcheck SC2002, SC2000 | judge+ask; never bulk (`prefer-includes` flips `NaN`) | lint-rule promotion | C-B2 |
| parallel-implementations | 6 | knip `duplicates` (array of arrays) → LLM judge (legacy alias vs deliberate per-name constant) | judge+ask | count ratchet | C-B3 |
| ui-slop | 6 | stylelint@17.16.0 + `stylelint-declaration-strict-value`@1.12.1 → distinct-value histogram; raw colour equal to an existing token | autofix colour → token; new tokens judge+ask | lint-rule promotion (strict-value per tokenized prop) | C-B2 |
| magic-literals | 6 | `literal_census.py` (not shipped: census not-built row) + C-B2 exemptions → LLM-judge hint list; py: ruff `PLR2004` (`judge: true`) | report-only | — | C-B2 |
| unused-exports-files | 7 | knip@6.41.0 `--include files,exports,types,nsExports,nsTypes,enumMembers` minus the project roster/baseline; py: vulture@2.16 `--min-confidence 80` | autofix loop: knip `--fix` → unused-locals → knip until stable | extend project roster / knip step; else count ratchet | C-B3 |
| unused-locals-params | 7 | target's `tsc --noEmit -p tsconfig.json` TS6133/6196; `--noUnusedLocals`/`--noUnusedParameters` forced on the CLI when the resolved tsconfig lacks them; py: ruff `F401 F841 ARG RUF059 B007` | autofix (TS LS `fixUnusedIdentifiers`) | tsconfig `noUnusedLocals`/`noUnusedParameters` on | C-B3 |
| unused-deps | 7 | knip deps via own `-c` (repo config, `rules` forced `error`); map `dependencies` / `devDependencies`; py: deptry `DEP002`/`DEP005` | autofix (manifest + lockfile) | tool gate (knip deps at error) | C-B3, C-B7 |
| unnecessary-deps | 7 | `e18e/ban-dependencies` (census ESLint pass); 0 on crash-dash, fixture fires | judge+ask | lint-rule promotion | C-B7 |
| undeclared-import | 7 | same knip run, `unlisted` only (drop `binaries`, `unresolved`); py: deptry `DEP001`/`DEP003` | judge+ask (exact-pin the added dep) | tool gate (knip `unlisted` at error) | C-B7 |
| dead-branches.const-flag | 7 | ast-grep `const-flag-ts.yml`; py: `const-flag-py` | judge+ask | count ratchet | C-B3 |
| debug-leftovers | 7 | ruff `T100 T203 ERA001` | autofix (safe-labelled) | lint-rule promotion | B3 |
| shadowed-variable | 8 | `@typescript-eslint/no-shadow` `{ignoreOnInitialization: true}`; py: ruff `A PLW2901 PLR1704` | engine (LS rename) | lint-rule promotion | C-B6 |
| agent-satd | 8 | py: ruff `FIX TD`, one counted row per file; TS/JS ast-grep `satd-agent-*` not shipped (census not-built row) | judge→fix | lint-rule promotion (ruff `FIX TD`) | C-B6 |
| legacy-idioms | 8 | ruff `UP` (minus the deprecated-api codes); shellcheck SC2006, SC2003 | autofix (safe-labelled) | lint-rule promotion | B6, C-B6 |
| overlogging | 8 | ruff `G LOG`: one counted row per file (density only) | report-only | count ratchet | B6 |
| style-naming-drift | 8 | shfmt@3.14.1 `-l`, only under the repo's `.editorconfig` | autofix | tool gate (shfmt) | B6 |
| py.complexity | 8 | python-simplifier `analyze_complexity.py` (judge feed; complexipy owns cognitive-complexity) | report-only | — | unmeasured |
| py.code-smells | 8 | python-simplifier `find_code_smells.py` (judge feed) | report-only | — | unmeasured |
| py.unpythonic | 8 | python-simplifier `find_unpythonic.py` (judge feed) | report-only | — | unmeasured |
| py.coupling | 8 | python-simplifier `find_coupling_issues.py` (judge feed) | report-only | — | unmeasured |
| comment-saturation.convo | 9 | ast-grep `convo-*` | judge→fix | pre-commit block | C-B6 |
| comment-saturation.hist | 9 | ast-grep `hist-*` + LLM judge | judge→fix | count ratchet; never a pre-commit block | C-B6 |
| comment-saturation.ratio | 9 | scc `Comment/(Code+Comment)` per file, ranked by repo p90, never absolute | report-only (judge input) | — | C-B6 |
| comment-drift | 9 | ruff `DOC` | judge→fix | lint-rule promotion | B6 |
| doc-drift | 9 | cite_probe git-deleted tier: missing cite ∈ `git log --diff-filter=DR --name-status`; drop deleted\|formerly\|retired\|was\|removed lines; exclude `**/archive/**`, vendored skills, dated research docs | judge→fix | count ratchet | C-B6 |
| instruction-file-rot | 9 | agnix@0.61.0 `REF-*`, `CC-MEM-001/004/011`, `XP-*` only; `AS-*`/`CC-SK-*` → skill-quality bucket; vendored skills excluded; `CC-MEM-012` off for `.claude/rules` | judge→fix | tool gate (agnix rot rules) | C-B6 |

## Python

python-simplifier category → class (every row `judge: true`): `overengineering` → speculative-generality (`thin_wrapper` →
needless-indirection), `dead_code` → unused-exports-files, `duplicates` → copy-paste-clones; others → `py.<category>`.
