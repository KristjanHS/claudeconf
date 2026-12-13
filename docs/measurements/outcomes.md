# Outcomes of agent-written commits

Few agent commits get reverted, and most reviews find something worth fixing first.

| Outcome | claudeconf | crash-dash | my-vector | transcribe-offline |
|---|---|---|---|---|
| Agent commits later reverted | 0% | 1% | 0% | 1% |
| Agent commits that fix a review finding | 7% | 1% | 17% | 6% |

Across the four repos, 0–1% of agent commits were later reverted and 1–17% fix a review finding.

The second row undercounts: it sees only `fix:` commits whose subject says "review".

## What reviews catch

Each finished stage goes to a fresh reviewer agent. Share of reviews by their worst finding:

| Review verdict | crash-dash (private history) | my-vector |
|---|---|---|
| Reviews that caught a Critical | 26% | 29% |
| Reviews that caught Important only | 64% | 65% |
| Reviews with no Critical or Important | 10% | 6% |

- Only reviews whose commit message tallies findings by severity are counted, and the reviewer sets the severity.
- You can't check the crash-dash column: its public history was squashed at release.
- Bugs found after shipping aren't tracked, and neither are delivery speed or defect rates.

## Reproduce

An agent commit is a non-merge commit with a `Co-Authored-By: Claude` trailer.

- First table: `python3 scripts/outcome_stats.py` in claudeconf, my-vector or transcribe-offline, and
  `node scripts/outcome-stats.mjs` in crash-dash.
- Second table: `python3 scripts/outcome_stats.py --reviews <repo checkout>`.

`make test` checks the claudeconf column and the second table against git history, and the other columns against
each project's README.
