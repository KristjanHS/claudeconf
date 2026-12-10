# AI-agent code debt: first-round research

This is the first research round behind the [taxonomy](taxonomy.md). It has two parts: a web research pass
(part A), and lessons from cleaning up agent-written debt in
[crash-dash](https://github.com/KristjanHS/crash-dash), my own TypeScript app (part B). The taxonomy later
merged this round with an academic and a practitioner pass, which are not published.

Legend: [S] is a sourced claim, [I] is my inference or a practitioner heuristic.

## A. Web research

### A1. Catalog

| # | Anti-pattern | Root cause | Detect | Safe fix |
|---|---|---|---|---|
| 1 | Reimplemented existing helpers / semantic (Type-4) clones | the agent can't see repo functions outside its context, and generating is cheaper than searching [S: A3-CodGen; arXiv 2601.21276] | text-clone tools miss these [S]; embedding similarity, or grep new function names and verbs against existing modules [I] | replace with the existing helper after checking that the contracts match |
| 2 | Copy-paste duplication, repeated literals | additive generation, no refactor step [S: GitClear] | jscpd, PMD CPD, Sonar S1192 (the top smell in agent PRs [S]) | extract at 3 or more uses, or when the copies must change together [I] |
| 3 | Defensive bloat (try/except around code that can't fail, redundant null checks) | RLHF rewards code that *looks* careful [S: Anaconda]; Anthropic documents it [S] | ruff BLE001 S110 E722 TRY203 TRY300 SIM105; the question "how can this fail, and what does the caller see?" | delete guards on internal paths; validate only at boundaries [S: Anthropic] |
| 4 | Silent error swallowing / fallbacks that hide failures | optimizing for "runs without crashing" [I] | S110, BLE001, eslint no-empty, semgrep `except: return None` | surface or log the error. This is a **behaviour change**: own commit, flagged |
| 5 | Unused vars and params, dead branches, stale flags | leftovers from iteration | ruff F841 F401 ARG; vulture; knip. The #2–3 smells across AI commits [S] | delete after checking dynamic, reflective and public-API use [I] |
| 6 | Narrating comments; comments that refer to the conversation ("as requested") | chain of thought leaking into the code | deslop skills [S]; regex `Now\|Next\|First\|Step \d`, `as requested\|updated to` [I] | delete; keep only comments that explain *why* |
| 7 | Comment and docstring drift | the code was edited, the comment wasn't | an LLM judge comparing comment to code; no good static tool [I] | fix or delete the comment |
| 8 | Over-abstraction / speculative generality (single-use helpers, pass-through wrappers, unrequested knobs) | a documented Claude tendency [S: Anthropic prompting guide] | functions with exactly one caller; wrappers whose body only delegates [I] | inline; drop unused options |
| 9 | Style and naming that don't match the codebase | model defaults override local convention; AI PRs have ~2× the naming and 2.66× the formatting issues [S: CodeRabbit] | linters and formatters; compare with sibling files [S: Cursor deslop] | conform to the file's existing style |
| 10 | Type escapes (`as any`, `# type: ignore`, `cast`) | the fastest way to silence the checker [S] | eslint no-explicit-any, ban-ts-comment; ruff PGH003 | fix the real type; if you can't, report it |
| 11 | Deep nesting / high cognitive complexity | conditions stacked one at a time | Sonar S3776 (#2 in agent PRs [S]); ruff C901 PLR0912 | early returns; no nested ternaries [S: Anthropic code-simplifier] |
| 12 | Backwards-compat shims / "v2" parallel implementations | fear of breaking callers it can't see [I] | new `*_v2\|_new\|_old\|legacy` files; count callers of the old symbol | delete if there are no callers; otherwise migrate, then delete |
| 13 | Debug leftovers, scratch scripts, TODOs, placeholder bodies | scratch iteration [S: Anthropic]; placeholder bodies [S: slopguards] | ruff T201 T100 ERA001 FIX TD; eslint no-console; untracked files | delete; turn real TODOs into issues |
| 14 | Magic numbers / duplicated literals | [I] | ruff PLR2004, Sonar S1192 | name the constant when it's reused or carries meaning |
| 15 | Test gaming (edited or deleted tests, special-cased inputs, hard-coded outputs) | optimizing to pass tests; in ImpossibleBench Claude mostly edited the tests [S] | diff the tests separately; grep src for literal values from the tests; new skip or xfail | restore the test, implement the general logic, report it |
| 16 | Test smells (over-mocking, asserting on mocks, tautologies, assertion roulette) | coverage-shaped output [S] | tests with no assertion on real output; `assert_called` as the only check; tsDetect / PyNose | assert on behaviour; mock only at boundaries |
| 17 | Excess verbosity (redundant annotations and docstrings on unchanged code) | [S: dabit3/deslop; Anthropic] | diff-scoped review | revert additions to lines the change didn't need |

### A2. Quantitative evidence

- GitClear 2025 (211M lines, 2020–24): cloned lines rose from 8.3% to 12.3%; moved or refactored lines fell
  from 25% to under 10% [S, vendor]. https://www.gitclear.com/ai_assistant_code_quality_2025_research
- arXiv 2603.28592 (302,579 AI commits in 6,299 repos): 9.1% of commits introduced issues (Claude 11.5%,
  Cursor 10.9%, Copilot 7.5%); 89.3% of the issues were smells. Top: broad exception handling 8.5%, unused
  vars/params 5.8%, unused argument 5.0%, shadowed variable 4.3%. 22.7% were still there at HEAD.
  https://arxiv.org/html/2603.28592
- arXiv 2601.20109 (MSR'26, 1,210 agent fix PRs, Sonar): 89% of issues were smells, about half of them
  CRITICAL; top rules S1192, S3776, S1172. https://arxiv.org/html/2601.20109v1
- arXiv 2601.21276 "More Code, Less Reuse": agent PRs had 1.87× the semantic redundancy (one repo, crewAI),
  and clone tools miss it. https://arxiv.org/html/2601.21276v1
- CodeRabbit (470 PRs): AI PRs had 1.7× the issues, and over 3× the readability issues.
  https://www.coderabbit.ai/blog/state-of-ai-vs-human-code-generation-report
- arXiv 2510.03029: LLM-written Java had 63% more smells, and the gap grows with complexity.
  https://arxiv.org/abs/2510.03029
- ImpossibleBench: GPT-5 exploited tests on 54% of conflicting tasks; a strict "flag bad tests" prompt cut
  it from 92% to 1%. https://openreview.net/pdf/f0edc0ee21784f063e1f7970ecbd360037762bb7.pdf
- Copilot-written Python tests: 47.4% had at least one test smell.
  https://sol.sbc.org.br/index.php/sbes/article/view/30398

### A3. Existing skills, prompts and tools

- Cursor `deslop`: scoped to the branch diff; matches style per file; no verification step.
  https://skills.sh/cursor/plugins/deslop
- Anthropic `code-simplifier`: scoped to recent changes, with a "don't over-simplify" section.
  https://github.com/anthropics/claude-plugins-official/tree/main/plugins/code-simplifier
- `ai-slop-cleaner` (oh-my-claudecode): locks behaviour with regression tests first; one smell per pass,
  safest first (dead code, then duplicates, then naming and errors, then tests); prefers deletion; no new
  dependencies; backs out a failed pass; a separate `--review` mode.
  https://claudeskills.info/skills/Yeachan-Heo/oh-my-claudecode/ai-slop-cleaner/
- Others: davila7 / fumiya-kume / s-hiraoku `deslop`; dabit3/deslop; deslop-mcp (dry-run fix); slopguards
  (PyPI).
- Anthropic prompting guide, "Overeagerness" section.
  https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/claude-prompting-best-practices
- Detectors: ruff, vulture, knip, jscpd / PMD CPD, SonarQube, semgrep, eslint, tsDetect / PyNose. Semantic
  clones need embeddings.

### A4. Safety principles

Preserve behaviour, and keep behaviour-changing fixes separate. Lock behaviour with tests first. One smell
per pass, safest first, re-verify after each, back out on red. Small commits; prefer deletion; reuse before
you create; no new dependencies. Conform to local style. Never weaken a test to get green. Review separately
from writing. Check dynamic dispatch and public API before deleting "dead" code. Don't over-correct into
dense code.

## B. Lessons from crash-dash

crash-dash had already been through several rounds of agent-debt audits and guards. This part digests
those plans.

**Stack**: Node/TypeScript (strict, with `noUncheckedIndexedAccess`), Vitest, Supabase/Postgres on Vercel
with crons, vanilla-JS `public/`, type-aware ESLint 9, knip, Stryker, gitleaks / osv / semgrep / zizmor.

### B1. Debt classes found

Duplication (parallel date and parse helpers, one retry loop per feed); dead exports, which came back after
being removed; speculative generality; god files; barrels and import cycles; layering violations (IO in the
pure core); swallowed errors and default masking (empty and comment-only catches, literal returns,
`.catch(()=>…)`, `?? 0`); type escapes (an AST count found about 6× more `!` than a regex did);
inconsistent patterns (several retry styles); timezone bugs; magic numbers; test rot (tautologies, heavy
`vi.spyOn`); comment rot; doc drift; env drift; dependency bloat and slopsquatting; security; serverless
issues (unbounded fetches, non-idempotent crons); database issues (PostgREST's default row cap silently
truncating reads); symptom fixes and reward hacking.

### B2. Root causes

Detectors catch symptoms. A guard whose cheapest green is "add a row to the allowlist" just moves the
inflow into the allowlist.

- One degrade channel had two jobs, so many sites fell back to `console.warn`, which Vercel discards.
- There was no shared HTTP client: raw fetches, several wrappers and several retry loops.
- Clock and env were read as default parameters.
- There were no IO ports, so the only test seam was `vi.spyOn`.
- `!` was the fastest way to green under `noUncheckedIndexedAccess`.
- A cap on handler count didn't name the module handlers should move to.
- Guards duplicated their own file walks, and allowlist reasons were free text.
- The loop was open: the census only counted HEAD, not what new commits added.
- Barrels hid unused exports from knip.

### B3. Guards built and rejected

Built:

- a debt census with `--since=<rev>` (later retired);
- a shared scan harness: rows of `{file, code, count, reason}`, an enum of reasons, a failure on stale rows,
  and a fixture proving the scan can fail;
- an AST scan for silent failures;
- type-aware ESLint with `eslint-suppressions.json`. It is count-based, so a fix plus a new hit nets to zero;
- boundary guards: raw fetch in one module only, the wall clock read at a few entry points, `ENV_KEYS` equal
  to `.env.example`, no `.json()` in feeds;
- architecture rules (the pure core never imports IO) and an import-cycle allowlist;
- a size ratchet with ceilings;
- a knip test;
- Stryker on demand, with an equivalent-mutants file and no `Stryker disable`;
- test hygiene (`.only`, `.skip` without a reason, `expect` inside `if`);
- a timezone test run; exact version pins;
- `public/` hygiene; doc cite resolution; a live RLS check; cron idempotency;
- a PreToolUse hook that asks before edits to baselines, goldens and allowlists, `--no-verify`,
  `vitest -u` and `npm install <new>`.

Rejected:

- a PostToolUse tsc hook;
- a function-length ratchet;
- jscpd as a gate (one-off runs only);
- `as` and `!` counts as gates;
- paid tools;
- CI-only guards (CI minutes ran out);
- zod;
- mutation testing as a gate.

### B4. Lessons for a reusable skill

- Use AST counts, not regex, and measure each detector's precision: sample 15–20 hits and drop the detector
  below about 70% true positives. Decide each metric's decision rule before looking at the results.
- Watch inflow, not totals: how fast new sites appear, not how many exist at HEAD. A class that keeps growing gets a second root-cause
  pass, not another allowlist row.
- **Order:** security → silent failure → test trust (mutation) → structure → duplication → dead code →
  docs. Retire barrels before running knip; build the HTTP seam before running jscpd.
- Each class closes with its guard in the same slice.
- Fix the root cause so the right move becomes the shortest path (required params, a single seam, an
  `at()` that throws).
- **Guard shape:** an allowlist, a failure on stale rows, a fixture that must fail, and a failure message
  that says what failed, why, the right move, and what never to do.
- **Traps:**
  - size limits caused cosmetic file splits. Use bucketed ceilings with at least 150 lines of headroom,
    set once;
  - the mock ratio aims at the wrong thing. Rank by the share of `toHaveBeenCalled*` assertions instead;
  - count-based suppressions hide swaps;
  - don't delete anything before the tests can fail;
  - agents edit baselines, which is why the ask-hook exists;
  - interaction-only tests get rewritten, not deleted;
  - mutation runs need confirming reruns.
- **Silent-failure fixes** route the error to the existing channel; they never add a throw.
- **Working preferences**: no stops mid-run; new devDependencies are fine but exact-pinned; local Vitest
  scans over ESLint rules unless type information is needed; probe and script code stays out of the gates;
  LLM review runs in a fresh subagent; don't redo audits that already ran.

## Limitations

- Part A is a single web pass. Vendor reports (GitClear, CodeRabbit) measure the problem their products
  sell against, and the arXiv figures are mostly preprints.
- Part B comes from one TypeScript app maintained by one person. Treat it as examples of what can happen,
  not as rates.
- The later academic and practitioner passes revised some of these calls (for example, defensive bloat is
  relocated, not deleted). Where this page and the [taxonomy](taxonomy.md) disagree, the taxonomy wins.
