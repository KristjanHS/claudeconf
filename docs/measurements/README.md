# Measurements

Numbers from my own Claude Code usage records. Each page includes the method, so you can reproduce it. These pages give ratios and per-request figures.

- [context-cost-model.md](context-cost-model.md): where the bill goes, what a token costs once it's in context, and the levers ranked.
- [usage-double-counting-trap.md](usage-double-counting-trap.md): summing usage per record inflates totals about 3.4x. Dedupe by request id.
- [deferred-tools-net-measurement.md](deferred-tools-net-measurement.md): deferring tool schemas wins by at least about 6 times in my sessions at the central schema-size estimate.
- [subagent-delegation-findings.md](subagent-delegation-findings.md): when a sub-agent is worth its startup tax. This one is a literature review; I didn't measure it myself.

Start with the cost model. Before you run anything on your own transcripts, read the double-counting trap.
