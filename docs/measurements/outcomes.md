# Outcomes of agent-written commits

Across the four repos, 0–1% of agent commits were later reverted and 1–17% fix a review finding. Few reverts
doesn't mean few bugs: I don't track bugs found after shipping, delivery speed or defect rates.

The four are my own: [claudeconf](https://github.com/KristjanHS/claudeconf), this Claude Code setup;
[crash-dash](https://github.com/KristjanHS/crash-dash), a live market-danger gauge;
[my-vector](https://github.com/KristjanHS/my-vector), a server for the Vector robot; and
[transcribe-offline](https://github.com/KristjanHS/transcribe-offline), offline speech-to-text.

| Outcome | claudeconf | crash-dash | my-vector | transcribe-offline |
|---|---|---|---|---|
| Agent commits later reverted | 0% | 1% | 0% | 1% |
| Agent commits that fix a review finding | 8% | 1% | 17% | 5% |

"Reverted" means undone by a later `Revert` commit, not repaired by a new fix. The second row undercounts: it
sees only `fix:` commits whose subject says "review".

## What reviews catch

A [fresh reviewer agent](../delivery-process.md#the-loop) judges each finding Critical (must fix), Important
(should fix) or a suggestion. Only reviews whose commit message tallies findings by severity are counted. One
that found nothing may leave no tally, so these shares probably overstate how often a review finds something.
Share of counted reviews, by worst finding:

| Review verdict | crash-dash (private history) | my-vector |
|---|---|---|
| Reviews that caught a Critical | 26% | 29% |
| Reviews that caught Important only | 64% | 65% |
| Reviews with no Critical or Important | 10% | 6% |

You can't check the crash-dash column: its public history was squashed at release.

## Reproduce

An agent commit is a non-merge commit with a `Co-Authored-By: Claude` trailer. Later commits can shift what the
scripts print.

- First table: `python3 scripts/outcome_stats.py` in claudeconf, my-vector or transcribe-offline, and
  `node scripts/outcome-stats.mjs` in crash-dash.
- Second table: `python3 scripts/outcome_stats.py --reviews <repo checkout>` in claudeconf.
