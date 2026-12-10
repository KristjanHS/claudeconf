---
name: ai-debt-sweep
description: ONLY on /ai-debt-sweep. Whole-repo AI-debt census → ranked, sliced cleanup plan for qimpag.
---

# ai-debt-sweep — session 1: census → rank → rulings → plan

$ARGUMENTS — target repo path (default: cwd). Session 2 = `/qimpag docs/plans/<date>-ai-debt-sweep.md`.
Session 1 never edits target code; its only writes are the plan + census JSON (§6). Census writes nothing under
the target but EXECUTES its code (knip plugins load its vite/vitest/eslint configs via jiti; tsc / typescript-eslint
run its `typescript`) — census only a repo you would run `npm test` in.

Every cut comes from per-family studies behind this skill; `B*` / `C-B*` tags in the references are labels only — legend at the top of [catalog.md](references/catalog.md).

| File | Use |
|---|---|
| [references/catalog.md](references/catalog.md) | class → tier, detect, default policy, guard shape |
| [references/guards.md](references/guards.md) | guard shapes + how a slice reuses the target's harness |
| [references/plan-template.md](references/plan-template.md) | skeleton of the generated plan; slice + gate blocks |
| `references/tools-{multi,typescript,python,shell}.md` | per tool: pinned version, census invocation, exemptions, C verdict |

## 1. Preflight

1. `git status --short` clean; `BASE=$(git rev-parse HEAD)`; run the repo's own gate (read `CLAUDE.md` /
   `package.json` / `Makefile`) → green baseline. Red → stop and report; never census a red tree.
2. Prior work: newest `docs/plans/*-ai-debt-sweep.census.json` → `--since` input. A class an open plan or
   audit in `docs/plans/` already owns → skip it, cite that plan.
3. Build the **subtract table** `(class, guard path, action: skip | subtract | tag)` from the signals below.
   A guarded class is never re-reported; a silenced row is tagged `silenced`, ranked below new rows.
4. Stack: `--stack auto` unless the repo mixes stacks you want split. TS ≥7: the `oxlint --type-aware` path is not
   built — census emits a skipped `oxlint` row; list the typed-rule classes as unverified in Coverage.

| Signal (e.g. crash-dash) | Action |
|---|---|
| `eslint-suppressions.json` | census bypasses it; its rows tagged `legacy`, shown as a separate column |
| knip `rules.*: off`, knip baseline / unused-export roster (`scripts/unused-exports.test.ts` ROSTER) | census always passes its own JSON `-c` (a `knip.ts`/`.js` config is not parsed → knip defaults); subtract roster rows |
| layering test (`arch-rules.test.ts`) | skip `layering-violation`; none → ask layer prefixes in §5, never infer from dir names |
| vitest `requireAssertions`, test-hygiene scan, mutation-equivalents file | skip/demote static test-trust classes |
| store-read roster test (`src/store-reads.test.ts`) | `unbounded-fetch` = guarded natively, no slice |
| tsconfig `noUnusedLocals`/`noUnusedParameters` | unused-locals already gated → skip |
| no formatter config | skip style/format classes |
| CI step already running jscpd / knip / depcruise / agnix | class guard exists → slice extends it ([guards.md](references/guards.md)) |

## 2. Census

```
python3 <skill>/scripts/census.py <repo> [--stack ts|py|sh|auto] [--since <prior census.json>] [--out <path>]
```

| Row | Fields |
|---|---|
| finding | `{class, tier, tool, adapter, file, line, symbol, key, msg}` (+ `count`, `judge`, `legacy`, `unranked`); `key` = `class::file::symbol` (`<module>` at module scope); complexity `key` = `file::fn@line` |
| skipped adapter | `{adapter, status: "skipped", reason}` (`not built: …` = catalog detector without a producer) — never read as clean; list it in the plan's Coverage table |
| degraded adapter | `meta.adapters.<name>.status = "degraded"` + `degraded` reason (e.g. eslint parse errors in ≥20% of files) — partial; excluded from `--since` deltas |

- Python: the `simplifier` adapter already runs the python-simplifier analyzers and maps their categories per
  [catalog.md](references/catalog.md) §Python — never run python-simplifier's `analyze_all.py` by hand.
- Apply the subtract table; `--since` delta = inflow per class (new keys + count rises), over adapters `ok` in both runs.
- Security-tier rows → hand off to a security review (e.g. a `security-reviewer` skill if you have one; list them in the plan); never slice them here.

## 3. Precision sample

- Per class with hits: seeded sample `n = min(15, hits)` (`random.seed(<int>)`, record the seed).
- LLM judge per site: `TP | FP` + one-line reason against the class row in [catalog.md](references/catalog.md).
- Precision <70% → demote the class to report-only hints; an FP cluster → record its exemption for the plan.

## 4. Rank

1. Tier order (catalog): security → silent failure → test trust → types → structure → duplication → dead
   code → hygiene → docs.
2. Within a tier: judged precision × hit count; churn (`git log --numstat --since=12.months`) = tiebreak only.
3. Sequence overrides: `barrel-files` before dead-code, `import-cycle` and move slices; dead-code loop runs
   knip `--fix` → unused-locals → knip until stable.

## 5. Rulings

- Each class starts at its catalog default policy.
- ONE batched `AskUserQuestion` round: one question per behavior-changing (`judge+ask`) class, never per
  site; options = default | narrow scope | report-only. Add the layering-prefix ask here if §1 needs it.
- Record answers in the plan's Rulings table; notes override the picked option.

## 6. Write the plan

1. `docs/plans/<date>-ai-debt-sweep.md` from [plan-template.md](references/plan-template.md): stages in rank
   order, each slice 1 class, ≤10 files / ~300 changed lines, split by directory; each = fix + guard + gate.
2. `docs/plans/<date>-ai-debt-sweep.census.json` = the census output, beside the plan.
3. Commit both in the target repo: `git commit -m "docs(plans): ai-debt sweep <date>" -- <plan> <census.json>`.
4. Print `/qimpag docs/plans/<date>-ai-debt-sweep.md` and, if any security rows, the security-review hand-off list.

## Never

- Use a DROP-listed tool (each `tools-*.md` lists them) or run mutation / Stryker / coverage-context.
- List sites for a count-ratchet class (`type-escape`); report a class a project guard already owns.
- Run the ESLint census without `--no-config-lookup -c <bundled> --suppressions-location <{} file> -f json`.
