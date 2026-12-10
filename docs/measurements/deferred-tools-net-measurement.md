# Deferred tool schemas: does the saving survive the cache penalty?

Claude Code can defer tool schemas: rarely used tools stay out of the context until the agent fetches
them with `ToolSearch`. That lowers the startup floor on every call. The catch is that a fetch changes
the prompt prefix and can force a cold cache re-write. I wanted to know which side wins.

**Result: in my sessions, deferral wins by at least about 6 times** at the central schema-size
estimate. It wins because only 12.7% of sessions
ever fetch a deferred tool.

## Method

- Corpus: the top-level transcripts of sessions across all my projects. Sub-agent transcripts excluded.
- A firing counts only when `ToolSearch` appears as an assistant tool-call block. String matching
  overcounts by about 1.8x, because the harness's own reminder text mentions the tool.
- Cost of a firing, measured: the cache-write tokens on the assistant turn right after the fetch. I
  use that raw spike as the cost. It is an upper bound, because part of it is the write that turn
  would have made anyway.
- Saving from deferral, estimated: the schema footprint `F` cannot be read from a transcript. The fetch
  result is only a reference; the schema text never appears. I used `F` of about 5,000 tokens (about
  20 deferred tools at about 250 tokens each), with 2,000 to 8,000 as the range.
- Price multipliers from [context-cost-model.md](context-cost-model.md): cache write 1.25x, cache
  read 0.1x.

## Numbers

| Metric | Value |
|---|---|
| Sessions with at least one real `ToolSearch` | 12.7% |
| Of those, fired mid-session (early means fewer than 5 assistant turns) | 88% |
| Mean API calls per session | 84 |
| Cache write on the turn after a firing: median / mean | 56,761 / 59,294 tokens |

Per session, deferral saves `F x (1.25 + 0.1 x later calls)`, which is about 9.6 x `F` at 84 calls. The
cost is at most the mean spike per firing times the share of sessions that fire.

| Schema footprint `F` | Benefit to cost, at least |
|---|---|
| 2,000 tokens | ~2.5x |
| 5,000 tokens (central) | ~6x |
| 8,000 tokens | ~10x |

At the central estimate the net saving is at least about 40k tokens per session.

## What would flip it

- **Schema footprint.** Break-even is `F` of about 800 tokens. For 20 tools that means about 40 tokens
  per schema, which is not plausible.
- **Firing rate.** Break-even is about 80% of sessions firing. Mine is about 13%. This is the
  sensitivity that matters: a workload that leans on deferred tools in most sessions could flip.

## What to do with it

Keep deferral on. The lever is when the fetch happens, not whether. Nearly all the cost sits in the
sessions that fired mid-session, with a large prefix to re-write. The sessions that fired early paid
almost nothing. So: if a session will need a deferred tool, fetch it in the first turn.

## Caveats

- The benefit side rests on an estimated footprint, not a measured one. The sensitivity table is there
  for that reason.
- The cost side is overstated. It is the raw spike with no baseline subtracted, and some of the spikes
  are 5-minute cache expiries that happened to follow a fetch, not the fetch itself.
- The cost side counts raw re-written tokens. The benefit side is price-weighted. Weighting the cost at
  1.15x narrows the margin to a bit over 5x. The sign does not change.
- One developer's sessions. The firing rate is a property of my tool mix.

## Check it yourself

1. Dedupe usage records by request id first: [usage-double-counting-trap.md](usage-double-counting-trap.md).
2. Find assistant tool-call blocks named `ToolSearch`. Do not grep the raw text.
3. For each, take `cache_creation_input_tokens` on the next assistant call. Subtracting the session's
   median value of that field gives a tighter cost; the raw value is an upper bound.
4. Compare `firings x mean spike` with `F x (1.25 x sessions + 0.1 x (calls - sessions))` for your own
   estimate of `F`.

The script I used is in my private config and is not published.
