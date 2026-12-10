# Tools — TypeScript / JavaScript

`$T` = `~/.cache/ai-debt-sweep/tools-<lockhash>/node_modules/.bin` (`npm ci` once from the bundled `tools/package.json`).
Missing tool → skipped-adapter row, never a silent 0. Every command runs from the target repo root.

`B*` / `C-B*` = study tags (legend: [catalog.md](catalog.md)); shipped probes live in `<skill>/scripts/` and `<skill>/tools/`, "not shipped" rows have none.
`C verdict` = measured on crash-dash (the `C-B*` runs); precision = sampled TP/n on an already-swept repo (the seeded fixtures in `evals/` decide recall).

## ESLint census — one pass, bundled config

```
CENSUS_ROOT=$PWD $T/eslint --no-config-lookup -c <skill>/tools/eslint.census.mjs \
  --suppressions-location <tmp>/empty-supp.json -f json <roots>
```

| Flag / rule | Value |
|---|---|
| `empty-supp.json` | must exist and contain `{}`; a missing path exits 2 |
| omitting `--suppressions-location` | the repo's `eslint-suppressions.json` hides rows and exits 2 (7 of 10 groups hit this) |
| exit 2 | not a crash; parse the JSON anyway |
| `ruleId:null` message | tool failure (parse error), never a finding |
| config | `basePath` + `parserOptions.tsconfigRootDir` = `process.env.CENSUS_ROOT`; `projectService: true`; `reportUnusedDisableDirectives: "off"` |
| ignores | `node_modules dist coverage .stryker-tmp`, project archive dirs, `**/*.test.*`, `**/*.test-helpers.*`, `src/test-helpers.ts`, `*.min.js` |
| suppressed-in-project | read the repo's `eslint-suppressions.json` separately → `legacy: true` on a row whose (file, rule) raw count ≤ the suppressed `count` (ESLint reports all once exceeded) |

| Rule (plugin) | Options | Exemptions / post-filter | C verdict | Class | Fix |
|---|---|---|---|---|---|
| `@typescript-eslint/no-unnecessary-type-assertion` | — | revert fixes `tsc` rejects (TS2322: `(c ? "A" : "B") as Union` in an object literal widens) | KEEP 93% (C-B1); fix 11/15 (C-B4c) | redundant-type-assertion | `--fix` → `tsc` → `fixUnusedIdentifiers`; the one bulk-safe fixer |
| `…/no-unnecessary-type-conversion` | — | — | KEEP 93% pooled (C-B1) | redundant-type-assertion | review |
| `…/no-unnecessary-boolean-literal-compare` | — | value read from untyped JSON/DB rows | detect KEEP (C-B1); fix 1/2 (C-B4c) | boolean-literal-compare | review only, never bulk |
| `…/no-unnecessary-condition` | — | drop msgs containing ``since `<lit> <op> <lit>` ``; `let` assigned in a nested fn; `if (!(CONST op CONST)) throw`; TS-API `.parent` walks; `x.unref?.()` | KEEP 88% w/ exemptions (C-B1), 80% (C-B3) | misplaced-defensiveness, dead-branches | never bulk; rulings ask |
| `…/no-unnecessary-template-expression` | — | — | KEEP n=1 (C-B4c) | redundant-type-assertion | `--fix` |
| `sonarjs/cognitive-complexity` (+ `max-lines-per-function` as the function index, never a finding) | `15` (`tools/eslint.census.mjs`; no core `complexity` / `max-params`) | score parsed from the message → `complexity_finding`; exempt `**/archive/**` (config ignore), `main` in `scripts/**` | KEEP 78%; >25 auto-rank, 16–25 LLM judge, T=15 (C-B4a) | cognitive-complexity (long-function-file = scc, param-sprawl = ast-grep flag-call) | engine (§Refactor engine) |
| `@typescript-eslint/prefer-string-starts-ends-with`, `…/prefer-find`, `unicorn/prefer-array-find`, `unicorn/prefer-includes`, `e18e/prefer-object-has-own` | — | `prefer-includes` on `some(v => v === undefined)` = sparse-array parity check | KEEP borderline 70% (C-B2) | stdlib-reinvention | review |
| `sonarjs/no-identical-functions`, `sonarjs/no-duplicated-branches` | `[warn, 3]` | — | N/A-0 (fixture fires) (C-B2) | copy-paste-clones (in-file) | — |
| `sonarjs/no-duplicate-string`, `@typescript-eslint/no-magic-numbers` | threshold 3; not in the bundled config (TS magic-literals = census not-built row) | typed literals, `scripts/`, goldens, platform vocabulary, <3-letter-word strings; numbers ≥1000 or `_`-grouped only | 47% / 27% → LLM-judge hint list only (C-B2) | magic-literals | rulings ask |
| `@eslint-community/eslint-comments/require-description` | — | — | KEEP 2/2, low confidence (C-B5) | check-weakening | — |
| `@typescript-eslint/no-shadow` | `{ ignoreOnInitialization: true }` | — | KEEP 87% (C-B6) | shadowed-variable | rename |
| `@typescript-eslint/no-deprecated` | — | — | KEEP n=1 (C-B7) | deprecated-api | — |
| `e18e/ban-dependencies` | — | — | N/A-0, fixture fires (C-B7) | unnecessary-deps | — |
| core `no-unreachable`, `no-constant-condition`, `no-constant-binary-expression`; `sonarjs/no-gratuitous-expressions` | — | — | N/A-0, fixture fires (C-B3) | dead-branches | — |
| `@typescript-eslint/no-floating-promises`, `…/no-misused-promises` | — | — | N/A-0 true zero (C-B1) | concurrency-correctness | — |
| `unicorn/no-static-only-class`, `@typescript-eslint/no-extraneous-class`, `…/no-unnecessary-type-parameters` `-arguments` `-constraint`, `no-useless-default-assignment`, `unicorn/no-useless-override` | — | — | guard only: 0 on crash-dash, fixture fires (C-B4b) | class-as-namespace, speculative-type-gymnastics, speculative-generality (`no-useless-*`) | — |

Outside the census pass:

| Check | Invocation | Verdict | Class |
|---|---|---|---|
| unused directives | project's own config: `npx eslint -f json --report-unused-disable-directives-severity warn <roots>`; count `suppressedMessages` as the bulk-suppression row | N/A-0 (C-B5); an overlay reports every `disable X` as unused | check-weakening |
| `eslint-plugin-import-x` `no-cycle` | guard only; needs `importX.flatConfigs.typescript.settings` + `"import-x/resolver-next": [createTypeScriptImportResolver({ project })]`, else a silent 0 | KEEP guard (C-B4d); 3× slower than depcruise | import-cycle |
| `eslint-plugin-regexp` `no-super-linear-backtracking` | guard only on non-test prod paths; one hand-off row per untrusted-input site | 0/15 ranked (C-B7) | redos-regex → security-review hand-off |

## Other detectors

| Tool@pin | Census invocation | Exemptions / filters | C verdict | Class |
|---|---|---|---|---|
| tsc (target's own `node_modules/.bin/tsc`, else bundled) | `tsc --showConfig -p tsconfig.json` gate, then `tsc --noEmit --pretty false -p tsconfig.json` (`--tsBuildInfoFile <tmp>` when incremental) | forces `--noUnusedLocals`/`--noUnusedParameters` on the CLI when the resolved config lacks them (as-is when set, C-B3); TS6133/6196 → unused-locals (symbol = the unused name); TS2305/2552 → hallucinated symbol (not mapped yet) | N/A-0 true zero where the project gates tsc (C-B1, C-B3) | unused-locals-params, hallucinated-internal-symbol |
| knip@6.41.0 exports | `$T/knip --reporter json --no-exit-code --no-progress --no-config-hints --include files,exports,types,nsExports,nsTypes,enumMembers` | subtract project rosters/baselines (preflight); 6.41 also emits `namespaceMembers`/`catalog` keys | KEEP 100% after roster, 67% raw (C-B3) | unused-exports-files |
| knip@6.41.0 deps | `$T/knip -c <tmp copy of repo knip config, rules.* = error> --dependencies --reporter json --no-exit-code` | map only `unlisted`/`dependencies`/`devDependencies`; drop `binaries`, `unresolved` | KEEP `unlisted` 1/1; deps N/A-0 (C-B3, C-B7) | unused-deps, undeclared-import |
| knip `duplicates` | same exports run, `--include …,duplicates` | array of arrays → parallel-implementations behind an LLM judge | 33% (C-B3) | parallel-implementations |
| dead-code fix loop | knip `--fix` → TS6133 cleanup → knip, until stable | retire barrels first | B3 | unused-exports-files |
| dependency-cruiser@18.7.2 | `$T/depcruise <top-level dirs> -c <skill>/tools/census.depcruise.cjs -x '(^\|/)archive/' -T json --metrics -f <tmp>/dc.json` | read `summary.violations`, never the exit code (`-T json` exits 0); one row per `import-cycle` violation; `import-cycle-type-only` counted in stats only; barrel rows carry depcruise importer counts (replaces the `index.*`-only `barrel-import` rule); skip layering when a repo guard exists | KEEP 1/1 (C-B4d) | import-cycle |
| `cycle_breakers.py` | `python3 -I <skill>/scripts/cycle_breakers.py dc.json` (census imports `breakers()`; iterative Tarjan) | cut lands in the import-cycle row's msg | KEEP 1/1 cut (C-B4d) | import-cycle |
| ast-grep `barrel.pure` / `barrel.impure` | `$T/ast-grep scan -c <skill>/tools/sgconfig.yml --json=stream <files>` (one scan runs every bundled `tools/rules/*.yml`; files = git-listed JS/TS minus tests, archive, build dirs) | auto-fix pure only (fixer: `no-barrel-files/prefer-source-imports`); retire barrels before knip, cycle and move slices | KEEP 1/1 (C-B4d) | barrel-files |
| `ts-abstraction-probe.mjs` (ts-morph@28.0.0) param-never-passed | `node <tmp>/ts-abstraction-probe.mjs <root>` (copy of `<skill>/tools/`, `node_modules` symlinked to `$T/..`) | ported with porting-note fixes 1–3 + `fn(#i{a,b})` render; non-exempt rows only; `scripts/probe-*` rows say "rank below src/"; sibling-cluster collapse is left to the rank step | KEEP 93% (C-B4b); 117 s | unused-knobs |
| same probe, other kinds | same run | option-never-passed, always-same-literal → judge context; pass-through → judge pre-filter after `adds-default` + `narrows-arity` exemptions | 22% / 29% / 33% (C-B4b) | unused-knobs, needless-indirection |
| const-flag | same scan, `tools/rules/const-flag-ts.yml` | default policy keep; rulings ask | KEEP 1/1 (C-B3) | dead-branches |
| flag-call | same scan, `tools/rules/flag-call.yml` (TS/Tsx/JS) → census `flag_findings` | drop `expect(…)`/`.toBe*` callees + test-local helpers; aggregate by resolved definition | KEEP 71% (C-B4a) | param-sprawl (mode-flag) |
| io-in-loop | same scan, `tools/rules/io-in-loop-{ts,js}.yml` (+ `io-loop-ctx-*` loop-context rule) | `$C` regex `^(this\.)?(client\|supabase\|admin!?\|db\|sb)$` as an ast-grep constraint; census reads the innermost loop: skip `chunk(…)`/`+= N\|*CHUNK\|*BATCH\|*PAGE` headers, `attempt\|tries\|retry` headers, `.range(`/`.in(` bodies, page loops (`page\|cursor\|offset` + `break`), first-success loops (`continue` + `return`); tests and archive never scanned | 7% raw → KEEP w/ exemptions, 1 expected hit (C-B7) | io-in-loop |
| type-escape ratchet | same scan, `tools/rules/type-escape-ts.yml` (B1 rule minus the `any` arm) → one row per file, `count` = `!` + `as` (delta sums `count`) | count ratchet, never a site list; per-site only untyped DB-client `any` and `JSON.parse(…) as T` | ratchet KEEP; per-site 60% (C-B1) | type-escape |
| same-name module-scope families | same scan, `tools/rules/fn-top.yml` → census `family_findings` | entry names exempt (`main GET POST handler default run`); report families, not pairs; no `HELPER_DIR` side required | KEEP 73% (C-B2) | repo-helper-reimplementation |
| stylelint@17.16.0 + stylelint-declaration-strict-value@1.12.1 | `$T/stylelint <css files> --config <skill>/tools/stylelint.census.mjs --config-basedir $T/.. -f json -o <tmp>/out.json` | one row per (file, property): `count` + distinct-value histogram; one row per raw **colour** equal to a `--token` value (auto-fixable; a length matching `--radius` is not a token use); JSON also hits stdout when errored | KEEP 100% (C-B2) | ui-slop |
| `unused_class_members2.mjs` (ts-morph) | not shipped (census not-built row) | v2 heritage-aware skip only | N/A-0, fixture fires (C-B3) | unused-exports-files |
| `private_escape.mjs` (ts-morph) | not shipped (census not-built row) | fixture must-fire test in pytest | N/A-0, fixture 2/2 (C-B4d) | protected-member-access |
| fakegreen@0.1.0 | slice-diff guard only: `git diff <slice-base> \| $T/fakegreen --diff - --json --fail-on none --min-severity medium` | exclude `.claude/`; `test-focused` in test files only; exempt `describe.runIf(<env var>)`, described `@ts-expect-error`/`eslint-disable-next-line`, coverage rows of deleted files | census DROP 0/15; KEEP as read-only-tests guard (C-B5) | test-gaming, check-weakening |

## Refactor engine (refactor gate: plan-template.md)

| Step | Invocation / rule | Source |
|---|---|---|
| engine | `node <skill>/scripts/tsm-ls.cjs tsconfig.json <file> <l:c> <l:c\|-> "<refactor>" <action> [--rename N]` (ts-morph@28.0.0 `Project` + LS + `findRenameLocations`); 45–65 s/op | C-B4c |
| formatter | always after the engine: the project's formatter; none → `$T/biome format --write <files>` (@biomejs/biome@2.6.6) | C-B4c, B4c |
| forbid | never Extract Constant on an `&&`/`\|\|`/`??`/`?:` operand | C-B4c |
| forbid | never Inline variable into a callback or loop body; check: target refs not nested deeper than the declaration | C-B4c |
| gate | whole-program pre-emit diagnostics before/after; pre-refactor snapshot characterization; targeted tests | C-B4c, C-B5 |
| gate | `zz_old.ts` differential: copy the old module, shim `old(...structuredClone(args))` vs `new(...args)` with `isDeepStrictEqual`, repoint the direct test file | C-B4c |
| gate | `removed_guards.py` on the slice diff; tests read-only via fakegreen | `tools-multi.md` |
| TS ≥7 (NOT BUILT: census emits a skipped `oxlint` row) | `OXLINT_TSGOLINT_PATH=$T/tsgolint $T/oxlint --type-aware -c <cfg> -f json <roots>` with `"categories":{"correctness":"off"}`; ignores on the CLI or post-filter; ts-morph@28 bundles TS 6 | C-B1 |

## Bundled `tools/package.json` (ships in `<skill>/tools/`)

| Package | Version | Used by |
|---|---|---|
| `eslint` | 10.12.0 | census pass |
| `typescript-eslint` | 8.71.2 | census pass |
| `typescript` | 5.9.3 | typescript-eslint peer |
| `eslint-plugin-sonarjs` | 4.2.2 | cognitive, in-file clones, magic strings |
| `eslint-plugin-unicorn` | 79.0.0 | stdlib subset, class-as-namespace guard |
| `@e18e/eslint-plugin` | 0.8.1 | `prefer-object-has-own`, `ban-dependencies` (EBADENGINE on Node 22.19, runs) |
| `@eslint-community/eslint-plugin-eslint-comments` | 4.8.1 | `require-description` |
| `eslint-plugin-import-x` | 4.18.0 | `no-cycle` guard |
| `eslint-import-resolver-typescript` | 4.4.5 | `no-cycle` resolver |
| `eslint-plugin-regexp` | 3.3.3 | ReDoS guard |
| `eslint-plugin-no-barrel-files` | 2.3.0 | `prefer-source-imports` fixer only |
| `stylelint` | 17.16.0 | ui-slop (18.x: ERESOLVE against strict-value) |
| `stylelint-declaration-strict-value` | 1.12.1 | ui-slop |
| `knip` | 6.41.0 | exports, deps |
| `dependency-cruiser` | 18.7.2 | cycles, barrel imports |
| `ts-morph` | 28.0.0 | abstraction probe, class members, private escape, `tsm-ls.cjs` |
| `@ast-grep/cli` | 0.51.1 | every ast-grep rule (all stacks) |
| `jscpd` | 5.4.2 | clones (all stacks) |
| `fakegreen` | 0.1.0 | slice-diff guard |
| `agnix` | 0.61.0 | instruction-file rot |
| `oxlint` | 1.92.0 | TS ≥7 path |
| `oxlint-tsgolint` | 7.0.2006 | TS ≥7 path |
| `@biomejs/biome` | 2.6.6 | fallback formatter after engine edits |

## Porting notes (fix before reuse)

| Item | Fix |
|---|---|
| knip `duplicates` | `[[{name,line,col,pos}, …], …]` array of arrays; a flat `{name,line}` parse crashes |
| census watermark key | `file::fn@line` (`(anonymous)` collides on `file::fn`, 25 of 188) |
| `ts-abstraction-probe.mjs` fix 1 | exempt exported callables of a file reached by `await import("<spec>")` |
| `ts-abstraction-probe.mjs` fix 2 | suppress option-never-passed under a flagged param; skip bags forwarded whole; drop `Config` from the bag regex |
| `ts-abstraction-probe.mjs` fix 3 | `TEST_RE` += `(^\|/\|\.)test-helpers\.[cm]?[jt]s$` |
| `ls-refactor.cjs` | do not reuse (phantom lib errors); ship `tsm-ls.cjs` |

## DROP

- DROP: `no-console` — console is the app logger, 0/15 (C-B3, C-B6)
- DROP: `no-unused-vars` — 0/24; take TS6133 from tsc (C-B3)
- DROP: madge — 61 vs true 1 cycle; `-c` drops `detectiveOptions` (C-B4d)
- DROP: `no-barrel-files/no-barrel-files`, `import-x/avoid-barrel-files` as detectors — 0/15, 1/4 (C-B4d)
- DROP: ts-morph `impossible-guards.mjs` (v1 and v2) — 7%, v2 0/11 (C-B1)
- DROP: ast-grep `find-in-loop-ts` — 0/15 on 1379 hits (C-B7)
- DROP: `no-await-in-loop` — 13%; corroboration only (C-B7)
- DROP: `unbounded-select-ts` as-is — 0/18; native roster guards it (C-B7)
- DROP: `helper_candidates.py` v1 synonym/name-concept signal — 0/15, STOP bug (C-B2)
- DROP: fakegreen as a HEAD/history census — 0/15 per rule family (C-B5)
- DROP: `unicorn/prefer-math-min-max` — ISO-date strings → NaN (C-B2)
- DROP: `unicorn/prefer-at`, `prefer-string-replace-all`, `prefer-set-has` from stdlib-reinvention — modernization nits (C-B2)
- DROP: `no-empty-function`, `require-atomic-updates`, `no-restricted-properties` (`Date.now`) — 0/7 (C-B1)
- DROP: ast-grep masking-fallback rules raw (`ts-catch-literal-return`, `ts-promise-catch-default`, `ts-nullish-literal-default`) — 8/27/7% (C-B1)
- DROP: ast-grep `ts-tz-naive` `new Date($S)` arm, `ts-placeholder-*`, `ts-module-scope-store` raw — ≤40% (C-B1)
- DROP: ast-grep twin-symbol `parallel-impl-ts` — 0/15 (C-B3)
- DROP: `sonarjs/no-commented-code` — 0/1 TRIAL (C-B3)
- DROP: `@vitest/eslint-plugin` overlay as configured, `no-restricted-matchers`, ast-grep `tautology-assert-ts`, `interaction-only-test-ts`, literal-return + `gaming_join.py` — 0–20% (C-B5)
- DROP: `jsdoc/require-param`, `jsdoc/check-param-names`, `naming-convention`, `no-sequences`, log-entry/exit rules — ≤20% (C-B6)
- DROP: prettier without a project config — measures taste (C-B6)
- DROP: purgecss — 2/13, hint only (C-B2)
- DROP: `inline-passthrough.cjs` — 0 candidates; needs a cross-module variant (C-B4c)
- DROP: `no-unnecessary-condition` as a fixer — 7/15 (C-B4c)
