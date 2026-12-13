# Deferred tool schemas save more than they cost

Claude Code can leave rarely used tools out of the context until the agent fetches them with `ToolSearch`. Every
call gets cheaper, but a fetch can force a full cache re-write. **In my sessions the saving was at least about
6 times the cost**, at my middle estimate of schema size, because only 12.7% of sessions ever fetched a tool.

Keep deferral on. If you know a session will need a deferred tool, fetch it in the first turn, while there is
little cache to re-write.

## Numbers

A fetch was followed by a median cache write of 56,761 tokens, and 88% of the sessions that fetched did so
mid-session. The saving depends on how big the deferred schemas are:

| Schema footprint `F` | Benefit to cost, at least |
|---|---|
| 2,000 tokens | ~2.5x |
| 5,000 tokens (central) | ~6x |
| 8,000 tokens | ~10x |

It would flip if the schemas totalled under about 800 tokens, or if about 80% of sessions fetched a tool.

## Caveats

- The saving rests on a footprint I estimated and didn't measure; transcripts don't contain the schemas.
- The cost is the whole cache write after a fetch, some of which would have happened anyway. Pricing that write
  at its cache premium narrows the central margin to a bit over 5x.
- One developer's sessions, with sub-agents left out.

## Check your own

[Dedupe by request](usage-double-counting-trap.md), then find tool-call blocks named `ToolSearch`. Searching the raw
text overcounts by about 1.8x. Compare the average `cache_creation_input_tokens` on the next call, times the
number of fetches, with `F x (1.25 x sessions + 0.1 x (calls - sessions))`.
