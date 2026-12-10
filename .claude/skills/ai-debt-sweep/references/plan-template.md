# Plan template

Copy the block below to `docs/plans/<date>-ai-debt-sweep.md`; fill `<…>`. `qimpag` executes it as `## Stage N`
headers with `Stage N.M` slices.

- Stage order = rank order ([catalog.md](catalog.md) tiers), with `barrel-files` before dead-code, cycle and move stages.
- Slice: 1 class, ≤10 files / ~300 changed lines, split by directory; each = fix + guard + gate.
- `<skill>` = `~/.claude/skills/ai-debt-sweep`.

````markdown
# <repo> — AI-debt sweep <date>

Status: OPEN. Census: `docs/plans/<date>-ai-debt-sweep.census.json` @ `<BASE sha>`; prior: `<path | none>`.

## Rulings

| # | Class | Default policy | Ruling | Scope / exemptions |
|---|---|---|---|---|
| R1 | <class> | <judge+ask> | <answer; notes win> | <dirs, exemptions> |

## Coverage

| Adapter / class | Status | Reason |
|---|---|---|
| <adapter> | skipped | <reason from census row> |
| <class> | subtracted | <existing guard path> |

## Ranked findings

| Rank | Class | Tier | Hits | Δ since | Precision (n, seed) | Policy |
|---|---|---|---|---|---|---|

## Hand-offs

- Security review (e.g. a `security-reviewer` skill if you have one): <class, file:line list>.

## Stage <N> — <class> (tier <t>)

### Stage <N>.<M> — <class> in `<dir>/`

- Sites: `<file:line>` … (≤10 files, ~300 changed lines)
- Op: `<inline|extract|move|collapse|guard|delete-knob|rewrite>` | autofix rule `<id>`
- Fix: `<engine / fixer command>`
- Guard: `<shape>` at `<path>` (guards.md); must-fail demo in the commit message
- Gate: <autofix gate | refactor gate>
- Done when: target metric moved, guard fails on a seeded violation, suite green

## Stage <last> — Verify + review

1. `python3 <skill>/scripts/census.py . --since docs/plans/<date>-ai-debt-sweep.census.json` → each fixed
   class shows count down, no new keys.
2. The repo's full suite + type-checker + lint.
3. Dispatch `code-reviewer` over `<BASE>..HEAD`.
````

## Autofix gate

1. One rule family per commit; never mix with hand edits; safe-labelled fixes only, never bulk `--unsafe-fixes`.
2. `tsc` (or pyright) + TS LS `fixUnusedIdentifiers`; revert any site the type-checker rejects.
3. Suite green; sample 15 diffs for any fixer not labelled safe (`prefer-includes` flips `NaN`).
4. Every custom rewrite rule (ast-grep) ships with a must-fail fixture.

## Refactor gate

1. Clean tree, suite green, `BASE=$(git rev-parse HEAD)`.
2. Characterize: `toMatchSnapshot` / `toMatchFileSnapshot` of each touched function over the repo's fixtures,
   committed **before** the edit; never write tests after it.
3. Intent JSON per site: `{op, file, symbol|range, newName, why}`; one op kind per slice.
4. Apply in engine order: linter autofix → `<skill>/scripts/tsm-ls.cjs` (ts-morph LS) / rope / libcst → ast-grep
   rule with a must-fail fixture → LLM text edit only for guard inversion and verbose rewrite.
5. Engine rules: never Extract Constant on an `&&` / `||` / `??` / `?:` operand; never Inline variable into a
   callback or loop body.
6. Formatter pass; rename engine placeholders (`newFunction`) via LS rename.
7. Type-check; revert the site on any new diagnostic.
8. Tests read-only: fakegreen@0.1.0 `--diff` on the slice diff; any test-file hunk → stop and ask.
9. `git diff -U0 $BASE | python3 <skill>/scripts/removed_guards.py`; a flag = revert unless a Rulings-table entry approves its atom.
10. Surface check: no new export, public signature or file except a move target (`git diff --stat`).
11. Differential: old module → `zz_old.<ext>`; shim runs `old(...structuredClone(args))` vs `new(...args)` with
    `isDeepStrictEqual`; direct test file re-pointed at the shim. Pure Python: CrossHair `diffbehavior`. Delete before commit.
12. Targeted tests, then the full suite.
13. Metric proof: target metric moved in the slice's direction; flat → revert.
14. Commit fix + guard together; stop a site after 2 failed attempts.

LLM prompt block, verbatim into every LLM step:

> One refactoring kind only: `<op>`. Behaviour must stay identical for every input, including errors and edge
> cases. Do NOT remove any validation or safety check. Do not add features, parameters, exports, files or
> abstractions. Prefer explicit if/else or switch over nested ternaries or dense one-liners. Before editing, state
> the acceptance condition and the call sites you will touch. If the change needs anything outside this, stop
> and report instead.

Gate gaps (needs an explicit reviewer check): evaluation order / laziness, perf regressions, guard weakening reached
only by untyped runtime input, dropped `else` branches no test exercises (C-B4c).
