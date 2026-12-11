# Outcomes of agent-written commits

Two outcome shares for this repo and the three projects built with it, read from each repo's git
history up to the last edit of the page that carries them: this page for claudeconf, each project's
README for the others. An agent commit is a non-merge commit with a `Co-Authored-By: Claude` trailer. Every figure is
a share of those commits, so no commit counts, sizes or dates appear.

| Outcome | claudeconf | crash-dash | my-vector | transcribe-offline |
|---|---|---|---|---|
| Agent commits later reverted | 0% | 1% | 0% | 1% |
| Agent commits that fix a review finding | 6% | 1% | 17% | 5% |

Across the four repos, 0–1% of agent commits were later reverted and 1–17% fix a review finding.

## Definitions

- **Later reverted:** a later commit is `Revert "<its subject>"` or says `This reverts commit <its sha>`.
- **Fixes a review finding:** its subject starts with `fix:` (any scope) and names a review. A review
  finding fixed inside another commit, or in a subject that doesn't say "review", isn't counted, so this
  share undercounts review catches.

Not here: a mutation score (no repo keeps a mutation run in git or CI), delivery speed and defect rates.

## Reproduce

Run `python3 scripts/outcome_stats.py` in claudeconf, my-vector or transcribe-offline, and
`node scripts/outcome-stats.mjs` in crash-dash. Each project README carries its own outcome rows and a
test that checks them against that history (locally: a shallow CI clone skips it). Here, `tests/test_outcome_table.py` checks the claudeconf column
against this repo's history, the other columns against those READMEs when the repos are checked out
beside this one, and the summary sentence against the table.
