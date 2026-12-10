# Regrowth guards

Every fixed class lands its guard in the same slice commit. Report-only and hand-off classes ship none.

## Reuse the target's harness — first match wins

| # | Harness found in preflight | Slice does |
|---|---|---|
| 1 | an existing guard for this class (roster test, knip baseline, depcruise rule) | extend its roster / baseline |
| 2 | project lint config | add the rule at `error`; legacy sites go in the project's own suppressions baseline |
| 3 | project test runner | add one guard test reading a committed baseline JSON |
| 4 | hook framework (husky, lefthook, pre-commit) | add the pre-commit block there |
| 5 | CI workflow only | add a CI step |

- Never add a second harness when one exists; nothing exists → shape 3 with the repo's test runner.
- Copy the detector (ast-grep rule yml, probe config) into the target repo; a guard never calls the skill dir.

## Shapes

| Shape | Key / config | Fails when | Classes |
|---|---|---|---|
| count ratchet | baseline JSON `{"<class>::<file>::<symbol>": <count>}` (`<module>` at module scope) | a key appears or its count rises | defensiveness, io-in-loop, type-escape, param-sprawl, knobs, families, hist, doc-drift |
| complexity watermark | `{"<file>::<fn>@<line>": <score>}` | a function's score exceeds its watermark, or a new function exceeds the threshold | cognitive-complexity, long-function-file |
| lint-rule promotion | rule at `error` in the project config | any new site | deprecated-api, redundant-type-assertion, shadowed-variable, class-as-namespace, ui-slop |
| pre-commit block | ast-grep pattern ids on staged added lines | any match | `convo-*` only (no `satd-agent-*` rules ship) |
| tool gate | the tool's own fail-on-new mode | tool reports a new item | jscpd `--baseline-from-ref --fail-on-new-clones 0`, knip at `error`, depcruise `summary.error > 0`, agnix rot rules |
| slice diff guard | fakegreen@0.1.0 `--diff` on the in-flight slice (Stop / pre-commit) | any test-file hunk in a refactor slice → stop and ask | test-edits-in-refactor |

## Rules

- Count ratchet: a fixing commit rewrites the lower counts in the same commit; no count rises ever ships.
- Watermark: match `file::fn` first; `@line` only disambiguates same-name keys (`(anonymous)`), nearest line wins.
- Watermark never lives in `eslint-suppressions.json`.
- `hist-*` is judge + count ratchet, never a pre-commit block.
- Must-fail: seed one violation, run the guard, see non-zero, restore; paste the failing output in the commit message.
