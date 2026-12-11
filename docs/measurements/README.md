# Measurements

Numbers from my own Claude Code usage records. Each page includes the method, so you can reproduce it. These pages give ratios and per-request figures.

- [context-cost-model.md](context-cost-model.md): where the bill goes, what a token costs once it's in context, and the levers ranked.
- [usage-double-counting-trap.md](usage-double-counting-trap.md): summing usage per record inflates totals about 3.4x. Dedupe by request id.
- [deferred-tools-net-measurement.md](deferred-tools-net-measurement.md): deferring tool schemas wins by at least about 6 times in my sessions at the central schema-size estimate.
- [outcomes.md](outcomes.md): how agent-written commits turned out, from git history: the share later reverted and the share that fix a review finding, per repo.
- [subagent-delegation-findings.md](subagent-delegation-findings.md): when a sub-agent is worth its startup tax. This one is a literature review; I didn't measure it myself.

Start with the cost model. Before you run anything on your own transcripts, read the double-counting trap.

## Review findings per stage

Every stage ends with a code review by a fresh agent. Each column is the share of those reviews by worst finding, from that repo's git history up to this page's last edit.

| Review verdict | crash-dash (private history) | my-vector |
|---|---|---|
| Reviews that caught a Critical | 23% | 7% |
| Reviews that caught Important only | 59% | 80% |
| Reviews with no Critical or Important | 18% | 13% |

- A review counts when a commit message line that names it tallies its findings ("no Critical, two Important"). Findings fixed without a severity label aren't counted.
- crash-dash's public history was squashed at release, so its column counts the private history, which a public reader can't check. The my-vector column counts its public history.
- transcribe-offline's history tallies no review, so it has no column.
- Found after ship: no commit marks a finding that way, so there is no row. The nearest signal, agent commits later reverted, is in [outcomes.md](outcomes.md).
- Reproduce: `python3 scripts/outcome_stats.py --reviews <repo checkout>` prints a column, or nothing below ten tallied reviews. `tests/test_outcome_table.py` checks this table against it.
