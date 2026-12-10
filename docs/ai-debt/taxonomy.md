# A taxonomy of AI-agent code debt

This is the list of debt types I look for when cleaning up a repo that coding agents have worked in. It has
77 types plus one ranking signal. Each row says what the debt looks like, how strong the evidence is that
agents produce it, how to detect it, and whether fixing it changes behaviour.

It merges three research passes: a first round ([research-summary.md](research-summary.md)), an academic pass
and a practitioner pass. The two later dossiers and their probe code are not published; this page keeps
their conclusions and the sources they cite.

How to read the columns:

- **Evidence**: strong, medium, anecdotal, weak, or local. Local means I only saw it in
  [crash-dash](https://github.com/KristjanHS/crash-dash), my own TypeScript app. A bare id like `2603.28592`
  is an arXiv paper (`https://arxiv.org/abs/<id>`); a `[KEY]` resolves in [Sources](#5-sources).
- **Detect**: static-tool, custom-probe, LLM-judge or history-only. `+` means a combination.
- **Δbeh**: does the fix change behaviour? y (yes), n (no), s (sometimes).

## 1. Taxonomy

### Complexity

Complexity ranks first. Most of it is unneeded code, and it makes every later cleanup harder.

| id | type | description | evidence | detect | Δbeh | langs |
|---|---|---|---|---|---|---|
| cognitive-complexity | Deep nesting / cognitive-complexity growth | branches stacked one edit at a time; growth persists after adoption | strong: +41% complexity, persistent (2511.04427); S3776 #2 rule in agent PRs (2601.20109); complexity up in 36.9% of silent PRs (2601.21102) | static-tool | n | all |
| long-function-file | God functions / god files | logic piled into existing functions; monolith files | strong (vendor): refactor moves −70%, duplicated blocks +81% [GC26]; monoliths in 40–70% [OX]; medium (academic) 2605.13776, 2603.03823 | static-tool | n | all |
| param-sprawl | Long parameter lists / boolean-flag params | functions accrete params and mode flags instead of splitting | anecdotal: "parameter sprawl" [SIMPLIFY]; thresholds [SHIPYARD] | static-tool + custom-probe (flag always passed the same literal) | n | all |
| collapsible-conditional | Collapsible conditionals, nested ternaries, else-after-return | nesting that a guard clause or merged condition removes | medium: a subset of the S3776 evidence; nested ternaries banned by [ANT-CS] | static-tool (autofix) | n | all |
| speculative-generality | Over-abstraction | single-impl interface/ABC/Protocol, one-product factory, one-entry registry or strategy, unrequested features | medium: vendor strong [OX, ANT-PROMPT, SONAR-P, AP-BLOAT]; academic anecdotal (2503.05012) | custom-probe + LLM-judge (+ static-tool for a few rules) | n (s on public API) | TS, Py |
| needless-indirection | Pass-through wrappers / middle men | function, class or service whose body only delegates; single-caller helpers | medium: [SHIPYARD, AI-TOOLS-CMP]; agents add layers but rarely refactor for reuse (4.6% vs 12.9%, 2511.04824) | custom-probe + LLM-judge | n | TS, Py, sh |
| class-as-namespace | Class that should be a function or module | static-only, constructor-only or one-method classes | anecdotal: a 27-line `EmailValidator` class [AP-BLOAT] | static-tool | n | TS, Py |
| speculative-type-gymnastics | Over-complex type constructs | conditional, mapped or generic types beyond need; a type param used once | medium: 2.1–2.5× distinct advanced constructs per PR, d=1.45 (2602.17955) | static-tool + custom-probe + LLM-judge | n | TS |
| unused-knobs | Dead options / config knobs | optional params, option fields, flags, config or env keys no caller ever sets | medium: "flexibility not requested" [ANT-PROMPT, MCPDIR, SHIPYARD]; API redundancy misuse 5–15% (2503.22821) | custom-probe | s (external caller, CLI, prod env) | TS, Py, config |
| misplaced-defensiveness | Defence in the wrong place | redundant guards or try blocks on internal paths while real boundaries go unchecked | strong: broad except is the #1 issue, 8.5% (2603.28592); 90–100% [OX]; counter-evidence: error-path gaps 2× [CR], 43.1% less robust (2503.20197) | static-tool (type-aware) + custom-probe + LLM-judge | s (n for type-proven-dead checks, y when relocating) | TS, Py |
| redundant-code | Redundant constructs | explicit defaults, needless type args or assertions, useless catch/rename/return-await, double init | medium: redundancy misuse in 5–15% of failed samples (2503.22821) | static-tool (autofix) | n | TS, Py |
| verbose-implementation | Overbuilt straight-line code | a solution many times longer than needed ("190 lines for 13") | medium: 71.7 vs 50.6 lines per solution (2605.13776); −70% output with a concise prompt (2511.13972); [AP-BLOAT] | LLM-judge | n | all |

### Silent failure and type safety

| id | type | description | evidence | detect | Δbeh | langs |
|---|---|---|---|---|---|---|
| swallowed-exception | Swallowed errors | empty or comment-only catch; broad except plus pass or a literal return | strong: broad except 8.5%, 14.9% of Python issues (2603.28592); local in crash-dash | static-tool + custom-probe (AST) | y | all |
| masking-fallback | Failure-masking fallback | a default on error (`?? 0`, `.catch(()=>[])`), a safety downgrade on failure | medium: error masking +47% [GC26]; [CC-ISSUES]; `?? 0` defaults in crash-dash | custom-probe + LLM-judge (masking / grounded / fail-safe) | y | all |
| placeholder-or-mock-in-prod | Stub, mock or sample data on a prod path | simplified bodies, hard-coded returns, mock data on API failure, an in-memory store standing in for a DB | medium: agent self-admitted debt [EZAKI]; 2403.08937; [REPLIT, CC-ISSUES] | custom-probe + LLM-judge | y | TS, Py |
| hallucinated-internal-symbol | Non-existent project entity | undefined refs, used-before-assign, redeclared names | strong: undefined ref 4.9% (2603.28592); 11.26% of repo-level hallucinations (2409.20550) | static-tool | y | Py, JS (TS via tsc) |
| concurrency-correctness | Async / race errors | floating or misused promises, TOCTOU, blocking calls in async code | medium: ~2× in AI PRs [CR]; academic evidence weak | static-tool (type-aware) | y | TS, Py |
| brute-force-fix | Symptom fixes | raised timeouts, retries or memory, sleeps instead of a root-cause fix | medium: [BOECKELER]; crash-dash | history-only + custom-probe + LLM-judge | s | all |
| config-env-drift | Config / env / resource mismatch | wrong or undeclared config keys, env vars missing from `.env.example`, stale keys, wrong paths or tables | medium: non-code resources are 12.36% of hallucinations (2409.20550); [DOTENVDRIFT]; crash-dash | custom-probe + static-tool | s | any |
| clock-tz-handling | Clock / timezone hazards | wall clock or env read as default params; TZ-naive date math | local: crash-dash | custom-probe | y | TS, Py |
| non-idempotent-jobs | Non-idempotent cron / serverless jobs | reruns duplicate side effects | local: crash-dash | custom-probe + LLM-judge | y | TS |
| api-intent-misuse | Valid-but-wrong API choice | right syntax, wrong semantics (similar-name confusion) | strong: 20–30% of failed method-level uses (2503.22821); API conflicts 20.4% (2409.20550) | LLM-judge + tests | y | all |
| type-escape | Type escapes in code | `any`, `as`, `!`, `cast`, `# type: ignore` | strong: `any` 2.16 vs 0.24 per PR (2602.17955); in crash-dash an AST count found about 6× more `!` than a regex did | static-tool (AST, never regex) | s | TS, Py |

### Test trust

| id | type | description | evidence | detect | Δbeh | langs |
|---|---|---|---|---|---|---|
| test-gaming | Tests bent to pass | tests edited or deleted; inputs special-cased or outputs hard-coded in src | strong: GPT-5 exploited tests on 54% of conflicting tasks; a strict prompt cut it from 92% to 1% [IMPOSSIBLE] | history-only + custom-probe (test literals in src) | y | all |
| test-env-special-case | Prod code branches on the test env | `NODE_ENV==="test"`, `VITEST`, `"pytest" in sys.modules`, `CI` in src | medium: [FAKEGREEN] | custom-probe | y | TS, Py, sh |
| check-weakening | Silenced gates | eslint-disable/noqa/ts-ignore, a rule turned off, strict off, coverage lowered, `\|\| true`, `continue-on-error`, `--passWithNoTests` | medium: [FAKEGREEN] (22 rules), [CLEANSLOP] | static-tool + custom-probe (+ history-only for diffs) | s | all + CI YAML |
| test-smells | Static test smells | assertion roulette, conditional or no-assert tests, disabled or focused tests, tautologies | strong for LLM-written tests (2410.10628; Copilot 47.4% [SBES]); weak difference from human tests (2601.21194) | static-tool | n | all |
| interaction-only-tests | Over-mocking | the only assertions are on mocks or spies; mocks inside the unit | medium: first-round catalog #16; crash-dash | custom-probe (`toHaveBeenCalled*` share) | n (rewrite, never delete) | TS, Py |
| test-bloat | Redundant / verbose tests | new test functions instead of extending one; duplicated assertions; 31 vs 9.6 lines per test | medium: 2606.08588; the "lie of coverage" in 40–70% [OX] | custom-probe (test clones, unique mutant kills per test) | n | TS, Py |
| weak-oracle | Plausible-but-wrong code | passes the visible tests, diverges elsewhere; surviving mutants | strong: 29.6% divergent, 7.8% incorrect (2503.15223) | static-tool (mutation testing) | y | all |
| unrequested-behavior-change | Scope creep / drive-by edits | the patch changes more behaviour than asked | medium: 27.3% of divergent patches (2503.15223); 2601.15195 | history-only + LLM-judge | y | all |

### Structure, duplication, dead code

| id | type | description | evidence | detect | Δbeh | langs |
|---|---|---|---|---|---|---|
| layering-violation | Layering drift | IO or driver imports in the core; two modules own one decision | medium: 2512.04273; [APIIRO] (disputed); crash-dash | static-tool | n | TS, Py |
| import-cycle | Import cycles | modules import each other directly or transitively | local: crash-dash | static-tool | n | TS, Py |
| barrel-files | Barrel re-exports | `index` re-export files hide unused exports and feed cycles | local: crash-dash | static-tool + custom-probe | n | TS |
| protected-member-access | Encapsulation breach | reaching into `_private` members or internal modules | strong by volume: 4.1% (2603.28592) | static-tool | s | Py, TS |
| pattern-drift | Competing idioms (incl. inconsistent error types) | a second repository class, several fetch or retry styles, mixed throw / null / Result / log-and-continue | medium to anecdotal: [TIANPAN, VIBEDRIFT, AGIFLOW]; several retry styles in crash-dash | custom-probe + LLM-judge | s | TS, Py |
| copy-paste-clones | Type-I/III clones, persistent | copied blocks that recur and get merged | strong: recurring clones merged in 64–81% of cases, NiCad 94.3% precision [UCHOA]; +81% duplicated blocks [GC26] | static-tool | n | all |
| repo-helper-reimplementation | Semantic (Type-4) re-implementation | parallel versions of existing repo functions | strong: 1.87× (2601.21276); 2409.20550; cross-session 13.8%→50.8% (2609.35357, unverified) | custom-probe (embeddings, name-verb grep) + LLM-judge | s (contract parity) | all |
| stdlib-reinvention | Hand-rolled stdlib / framework | loops and helpers duplicating native APIs; a bespoke fetch wrapper | medium: "vanilla style" in 40–70% [OX]; [BOECKELER, SIMPLIFY] | static-tool (autofix) + custom-probe | s (edge-case parity) | TS, Py, sh |
| magic-literals | Duplicated / magic literals | repeated strings and numbers | strong: S1192 is the #1 rule in agent PRs (2601.20109) | static-tool | n | all |
| ui-slop | Duplicated / generic UI styling | inline styles instead of CSS vars; redundant CSS; default visuals | medium: [BOECKELER, SLOPCLEAN] | static-tool + custom-probe | n | CSS, JS |
| unused-locals-params | Unused vars / params / imports | | strong: 5.8% / 5.0% / 3.6% (2603.28592); S1172 #3 (2601.20109) | static-tool (autofix) | n (s on public API, callbacks) | all |
| unused-exports-files | Dead exports, files, class members | | local: in crash-dash, dead exports came back after a cleanup | static-tool | n | TS, Py |
| unused-deps | Declared-but-unused dependencies | | medium: tool-covered; [DEPDEC] | static-tool | n | TS, Py |
| dead-branches | Unreachable code, stale flags | constant conditions; flags never toggled | weak: no AI-specific source | static-tool + custom-probe | n | all |
| parallel-implementations | `v2` files / compat shims | `*_v2`, `_new`, `_old`, `legacy` beside the live original | anecdotal: first-round catalog #12 | custom-probe | s | all |
| trajectory-residue | Search-path leftovers | speculative edits, abandoned hypotheses, temporary changes | strong: TRIM cuts 17.9–32.9% [TRIM] | history-only + LLM-judge (+ custom-probe: unused new files) | n | all |
| debug-leftovers | Debug prints, `debugger`, commented-out code | | medium: first-round catalog #13; [ANT-PROMPT] | static-tool (autofix) | n | all |

### Hygiene, docs, repo artifacts

| id | type | description | evidence | detect | Δbeh | langs |
|---|---|---|---|---|---|---|
| shadowed-variable | Shadowed outer binding | | strong: 4.3%, 8.9% of JS/TS issues (2603.28592) | static-tool | n | JS/TS, Py |
| legacy-idioms | Outdated language idioms | `var`, comma sequences, pre-modern syntax | strong by volume: 2.4%, 1.9% (2603.28592) | static-tool (autofix) | n | JS/TS, Py |
| style-naming-drift | Style / naming / formatting off-convention | | strong: ~2× naming, 2.66× formatting issues [CR]; C0301 top rule (2601.21102) | static-tool + LLM-judge (naming vs sibling files) | n | all |
| overlogging | Excess or mis-levelled logs | entry/exit logs, WARN overuse, unlevelled `console.log` | medium: 85.8% overlogging (2508.04820); +30% log density, WARN overuse in 29.9% of repos (2604.09409) | static-tool + custom-probe (logs per function) | n | all |
| agent-satd | Agent-written debt admissions | "simplified", "for now", "in production you'd…", TODO | medium: agent self-admitted debt comments [EZAKI] | custom-probe (regex) + LLM-judge | s | all |
| workflow-complication | Dev-experience regressions | two run commands where one existed; a convoluted build | medium: [BOECKELER] | LLM-judge (scripts census) | n | any |
| comment-saturation | Comments restating code / narrating chain of thought | "Now we…", "as requested", redundant docstrings | medium: 90–100% [OX]; no academic measurement (2511.10271) | custom-probe (regex) + LLM-judge | n | all |
| comment-drift | Comment or docstring contradicts the code | | anecdotal: first-round catalog #7 | LLM-judge | n | all |
| doc-drift | Docs trail code | cited paths, commands and behaviour gone stale | medium: code edited first 4.7× as often (2608.20195); crash-dash | custom-probe (cite resolution) + LLM-judge | n | md |
| instruction-file-rot | CLAUDE.md / AGENTS.md / .cursorrules rot | bloat, stale commands, contradictions, duplicates across tools | strong: LLM-generated context files −0.5–2pp success, +20% cost (2602.11988); 77/155 never updated (2510.21413) | custom-probe + LLM-judge | n | md |
| agent-doc-spam | Agent working notes / summary files | `*_SUMMARY.md`, `IMPLEMENTATION_*.md`, `progress.txt`, per-folder READMEs | strong: working notes are 25.1% of doc interactions (2608.20195); [CURSOR-MD] | custom-probe (unlinked md, name regex, AI trailer) | n | any |
| scratch-files | Scratch scripts and stray copies | one-off scripts, test copies, temp or untracked files, `public/` leftovers | medium: first-round catalog #13; [ANT-PROMPT]; crash-dash `public/` | custom-probe | n | any |

### Dependencies, performance, security, signals

| id | type | description | evidence | detect | Δbeh | langs |
|---|---|---|---|---|---|---|
| deprecated-api | Deprecated / version-mismatched API | APIs from before the training cutoff | strong: deprecated-use rate 25–37%, 70–90% with old context (2406.09834); version-conditioned success 48–51% (2507.12367) | static-tool | s | TS, Py |
| hallucinated-dependency | Non-existent or slopsquattable package | | strong: 5.2% / 21.7% (2406.10279); 4.6–6.1%, with hallucinated names still registrable (2605.17062) | custom-probe (registry) + static-tool | y | TS, Py |
| undeclared-import | Import missing from the manifest | relies on a transitive or ad-hoc install | medium: 0.94% env conflicts (2409.20550) | static-tool | n | TS, Py |
| unpinned-added-dep | Unversioned new dependency | | medium: 25% unversioned (Py 17.5%, TS 0%) (2512.11589) | custom-probe | n | Py (TS rare) |
| unnecessary-deps | Redundant dependency | a new lib duplicates an existing dep or the stdlib | weak: only 1.3% of agent PRs add a dep (2512.11589); [DEPDEC] | static-tool | s | TS, Py |
| io-in-loop | I/O in loops / N+1 | a query or fetch per item | medium: ~8× excessive I/O [CR]; no academic effect found | static-tool + custom-probe | s | TS, Py, SQL |
| unbounded-fetch | Unbounded or silently truncated reads | no limit or range; PostgREST's default row cap truncates silently; CWE-770 | anecdotal + local: CWE-770 in 9.8% of Cursor PRs (2601.21102); crash-dash | custom-probe | y | TS, Py, SQL |
| inefficient-logic | Redundant computation / wrong data structure | | medium: 2503.06327 | static-tool + LLM-judge | s | Py (+ all) |
| resource-leaks | Unclosed handles or connections | | medium: leak violations for Sonnet 4 [SONAR-P]; academic evidence weak | static-tool | s | TS, Py |
| unvalidated-perf-change | Unmeasured performance "optimisations" | | medium: 45.7% vs 63.6% include validation (2512.21757) | history-only | s | all |
| injection-cwe-set | Injection / unsafe-API CWEs | CWE-22, 78, 79, 94, 95, 134, 330, 502 | strong: 2603.28592, 2604.19965, 2310.02059 | static-tool (semgrep) | s | all |
| hardcoded-secret | Secrets in code, config or bundles | | strong: ~2× leak rate [GITGUARDIAN]; [SONAR-P] | static-tool (gitleaks) | y | any |
| redos-regex | Catastrophic-backtracking regex | | strong in security PRs: CWE-1333 36.2% (2604.19965) | static-tool | n | JS/TS, Py |
| log-injection-sensitive-logs | CWE-117 / CWE-532 | unsanitised or secret-bearing log lines | strong for CWE-117 (88% [VERACODE]); medium for CWE-532 (2601.21102) | static-tool (semgrep) | s | all |
| missing-boundary-validation | Undefended external inputs | the inverse of misplaced-defensiveness | strong: XSS 86% [VERACODE]; error-path gaps 2× [CR] | static-tool + LLM-judge (boundary inventory) | y | TS, Py |
| supabase-rls-client-secrets | RLS gaps, `service_role` key in the bundle | | strong: [CVE-48757, ESCAPE, SYMBIOTIC] | static-tool + live probe | y | SQL, TS |
| authz-design-flaws | Privilege-escalation paths | | medium, disputed: [APIIRO]; criticism [REG] | LLM-judge / human | y | all |
| high-churn-code | Ranking signal: agent lines rewritten soon | not a debt type; it weights hot spots | medium: small effect (2604.00917, 2601.16809) | history-only | n/a | any |

## 2. Where the sources disagree

| topic | disagreement | ruling (why) |
|---|---|---|
| Defensive bloat | The first round says delete internal guards. The later passes show agents also *under*-defend boundaries (gaps 2× [CR]; 43.1% less robust, 2503.20197) | **misplaced-defensiveness**: move the check to the boundary, never blanket-delete. It can change behaviour, so it goes to the user as one batched question. Pairs with missing-boundary-validation. |
| Tier of defensive bloat | Academic pass: silent failure. Practitioner pass: type safety or structure | Complexity, because it is unneeded code, but the fix is handled with silent-failure care. |
| Length | Greenfield bloat (2605.13776, 2511.13972) vs SWE-CI, where agent patches are *shorter* but lack structure (2603.03823) | Both hold. Rank by cognitive complexity, not line count. No size gates: in crash-dash they caused cosmetic file splits. |
| Over-abstraction | Vendors call it strong [OX, ANT-PROMPT]; academia has no measurement; LLM object-oriented designs model *fewer* domain classes (2605.19901) | Keep at medium. It is abstraction in the wrong place next to missing domain abstraction. Precision sampling is mandatory. |
| Cyclomatic vs cognitive complexity | The first round lists C901 next to S3776 | Cognitive wins. Cyclomatic complexity and 120 other metrics don't predict understandability (Scalabrino TSE'19); cognitive complexity is validated against time and difficulty (2007.12520). |
| Excess logging | Practitioner pass: weak, merge into debug leftovers. Academic pass: medium (2508.04820, 2604.09409) | The academic measurement wins. Overlogging stays a low-tier hygiene item; CWE-117 and CWE-532 go to security. |
| Inconsistent error types | Both passes: weak | Merged into pattern-drift (census the idioms used per concern). |
| Lint suppressions | Academic pass: treat with type escapes. Practitioner pass: check-weakening | check-weakening wins, since it also covers CI YAML, coverage and test scripts. type-escape keeps `any`, `as`, `!` and `cast`. |
| Dependency bloat | Academic pass: refuted at PR level (1.3%, 2512.11589). Practitioner pass: medium [DEPDEC] | Keep unnecessary-deps at a low rank. An interactive `npm install` never shows up in PR data, so a hook that asks before new installs stays useful. |
| N+1 / excessive I/O | No academic study; ~8× in vendor data [CR] | Keep at medium on vendor evidence plus local evidence from crash-dash. |
| Excess comments | No academic measurement (2511.10271); 90–100% [OX] | Keep at a low tier; a prompt rule prevents most of it. OX percentages are relative, not per file [INFOQ]. |
| Agents' tests smellier | The difference is significant but the effect size is negligible (2601.21194) | Keep the type on absolute prevalence; drop the "AI-specific" framing. |
| Single-impl interfaces | The single-implementation probe flags them, but crash-dash built IO ports as test seams on purpose | Exempt any interface that has a test implementation or fake. |
| GitClear numbers | Secondary copies conflict | Cite the primary page only: +81% duplicated blocks, +47% error masking, −70% refactoring [GC26]. |

## 3. What this means for a cleanup tool

- **The LLM picks, an engine applies.** Raw LLM refactors are about 7% unsafe; re-applying them through a
  refactoring engine avoided all the buggy ones (2411.04444, 2401.15298). Use ts-morph/tsserver, rope/libcst
  or `ast-grep --rewrite`.
- **Rank complexity by cognitive complexity plus inflow** (how fast new sites appear, not how many exist at HEAD), weighted by churn hot
  spots. Never rank by cyclomatic complexity or line count, and don't add size gates.
- **Sample precision before trusting a probe.** Fan-in-of-one, pass-through, single-impl and unused-knob
  probes get a 15-hit sample judged by an LLM against a fixed rubric with the deletion test [BUILDER]. Drop
  the probe below 70% true positives.
- **Exempt list for abstraction probes**: exported or public API, ports with a test fake, framework handlers
  and callbacks, dynamic dispatch, wrappers that add a contract (retry, timeout, error channel), and
  allowlisted seams.
- **"Do NOT remove any validation or safety check"** goes verbatim into every simplify prompt [MCPDIR].
  Review then greps removed lines for `throw|raise|auth|valid|sanitize|limit`.
- **Defensive fixes relocate, never delete-only.** They change behaviour, so they go to the user as one
  batched question, together with the missing-boundary-validation inventory.
- **Default order of operations**: inline (the safest LLM refactoring, 87.5% at or above human quality) →
  drop unused params and knobs → guard clauses and extractions → merge duplicates. One kind of refactoring
  per slice.
- **Lock behaviour before refactoring**: prove the tests on touched functions can fail (incremental mutation
  testing), and run the whole suite per slice, since 29.6% of plausible patches diverge (2503.15223).
- **Prefer tools with a built-in ratchet or diff-against-a-ref** (complexipy, `eslint-suppressions.json`)
  as the regrowth guard before writing custom allowlist probes.
- **Prevention counts as a guard**: a concise-output rule in CLAUDE.md or AGENTS.md cut verbosity by 70% at
  equal accuracy (2511.13972), which makes it the regrowth guard for verbose-implementation and
  comment-saturation.
- **Seeds that must fail in an eval**: a removed boundary guard, a nested ternary replacing an `if`, merged
  look-alike functions, a deleted test-seam port, an inlined public export.
- **Where complexity goes in the ranking**: after type safety, before structure. A cleaner repo costs an
  agent roughly 7–8% fewer tokens [SONAR-TOK]. History-only types become diff guards, not rows in a
  snapshot census.

## 4. Handed to other tools

- **Security** (injection-cwe-set, hardcoded-secret, redos-regex, log-injection-sensitive-logs,
  missing-boundary-validation, authz-design-flaws) goes to a dedicated security review; a debt census only
  links its report. The same goes for supabase-rls-client-secrets and the supply-chain side of
  hallucinated-dependency.
- **Python refactoring analysis** goes to the `python-simplifier` skill's analyzers.
- **Profiling-backed performance work** (inefficient-logic, and unvalidated-perf-change beyond detection)
  goes to a measure-first performance audit.
- **Rewriting interaction-only tests** follows the `testing-anti-patterns` skill.
- **Process-level debt** (comprehension and verification debt [OSMANI]) and drive-by edits can't be counted
  in a census; only prevention rules help there.

## Limitations

- Many figures come from vendors (OX, GitClear, CodeRabbit, Sonar, Veracode) selling tools against the
  problem they measure. Percentages from different studies use different denominators and don't compare.
- Several arXiv ids are recent preprints. I haven't re-read every paper against the number quoted here, and
  two citations are marked unverified.
- "Local" evidence comes from one TypeScript app of mine. It shows the type exists, not how common it is.
- Detection methods are listed as what should work. Precision and recall depend on the repo, and need
  sampling there before a probe is trusted.

## 5. Sources

arXiv ids resolve as `https://arxiv.org/abs/<id>`. The others:

- OX https://www.ox.security/army-of-juniors · INFOQ https://www.infoq.com/news/2025/11/ai-code-technical-debt
- GC26 https://www.gitclear.com/the_ai_code_quality_maintainability_gap
- CR https://www.coderabbit.ai/blog/state-of-ai-vs-human-code-generation-report
- VERACODE https://www.veracode.com/press-release/ai-generated-code-poses-major-security-risks-in-nearly-half-of-all-development-tasks-veracode-research-reveals/
- SONAR-P https://www.sonarsource.com/company/press-releases/the-coding-personalities-of-leading-llms/ · SONAR-TOK https://www.sonarsource.com/fr/blog/a-cleaner-codebase-results-in-less-token-usage/
- ANT-PROMPT https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/claude-prompting-best-practices · ANT-CS https://github.com/anthropics/claude-plugins-official/tree/main/plugins/code-simplifier
- SIMPLIFY https://claudefa.st/blog/guide/mechanics/simplify-batch-commands
- BOECKELER https://martinfowler.com/articles/exploring-gen-ai/13-role-of-developer-skills.html
- AP-BLOAT https://agentpatterns.ai/patterns/anti-patterns/abstraction-bloat/ · SHIPYARD https://skills.lc/lgbarn/shipyard/lgbarn-shipyard-skills-code-simplification-skill-md
- MCPDIR https://mcp.directory/blog/stop-claude-code-over-engineering-2026 · BUILDER https://www.builder.io/blog/de-slop-ai-generated-codebase
- AI-TOOLS-CMP https://ai-tools-compared.pages.dev/how-to-prevent-ai-coding-tools-from-generating-overly-complex-solutions
- TRIM https://www.cs.columbia.edu/~junfeng/papers/trim/
- FAKEGREEN https://github.com/fitzyracing1/fakegreen · CLEANSLOP https://github.com/andy4917/Clean-All-Slop · SLOPCLEAN https://claudeskills.info/skills/Yeachan-Heo/oh-my-claudecode/ai-slop-cleaner/
- CC-ISSUES https://claudeissues.com/ (issues 31890, 41957; a mirror) · REPLIT https://replit.discourse.group/t/feedback-on-claude-s-tendency-to-produce-fallback-mock-implementations/7294
- DOTENVDRIFT https://github.com/KevinHansen90/dotenvdrift
- TIANPAN https://tianpan.co/blog/2026/04/17/ai-generated-code-maintenance-trap · VIBEDRIFT https://www.producthunt.com/posts/1187574 · AGIFLOW https://agiflow-app-production.pages.dev/blog/enforce-ai-architectural-patterns-mcp
- CURSOR-MD https://forum.cursor.com/t/claude-models-with-cursor-constantly-wastefully-generate-md-docs-files-violating-rules/147673
- APIIRO https://apiiro.com/blog/4x-velocity-10x-vulnerabilities-ai-coding-assistants-are-shipping-more-risks/ · REG https://theregister.com/2025/09/05/ai_code_assistants_security_problems
- CVE-48757 https://dbugs.ptsecurity.com/vulnerability/PT-2025-23236 · ESCAPE https://escape.tech/blog/methodology-how-we-discovered-vulnerabilities-apps-built-with-vibe-coding/ · SYMBIOTIC https://www.symbioticsec.ai/blog/we-scanned-1-072-vibe-coded-apps-98-had-security-flaws
- DEPDEC https://arxiv.org/html/2601.00205v2 · GITGUARDIAN: State of Secrets Sprawl 2026 (no URL captured)
- UCHOA https://mhepaixao.github.io/homepage/files/msr26lifecycle.pdf · EZAKI https://2026.msrconf.org/details/msr-2026-mining-challenge/28/ (mapping unverified)
- IMPOSSIBLE https://openreview.net/pdf/f0edc0ee21784f063e1f7970ecbd360037762bb7.pdf · SBES https://sol.sbc.org.br/index.php/sbes/article/view/30398
- OSMANI https://addyosmani.com/blog/comprehension-debt/ · Scalabrino TSE'19 https://www.cs.wm.edu/~denys/pubs/TSE'19-Understandability.pdf
