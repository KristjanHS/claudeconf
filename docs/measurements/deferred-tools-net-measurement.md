# Deferred tool schemas save more than they cost

Keep deferral on. Claude Code can leave rarely used tools out of the context until the agent fetches them with
`ToolSearch`. Every call gets cheaper, but a fetch can force a full cache re-write. **In my sessions
the saving was about 5 times the cost**, or about 3.5 times if cache writes are billed at the one-hour rate,
because only 12.7% of sessions ever fetched a tool. That rests on a footprint I
estimated and didn't measure, since transcripts don't contain the schemas: about 20 tools at about 250
tokens each, 5,000 in all.

If you know a session will need a deferred tool, fetch it in the first turn, while there is little cache to
re-write. 88% of the sessions that fetched did so mid-session, and a fetch was followed by a median cache write
of 56,761 tokens.

## Numbers

| Schema footprint `F` | Saving to cost |
|---|---|
| 2,000 tokens | ~2x |
| 5,000 tokens (central) | ~5x |
| 8,000 tokens | ~9x |

It would flip if the schemas totalled under about 900 tokens, or if about 70% of sessions fetched a tool.

## Caveats

- I counted the whole cache write after a fetch. Some would have happened anyway, so the ratios are too low.
- I priced cache writes at 1.25x input, the five-minute rate. At the one-hour rate, 2x, the
  central ratio is about 3.5x, and it would flip at about 1,400 tokens or 45% of sessions.
- One developer's sessions, with sub-agents left out.

## Check your own

1. [Dedupe by request](usage-double-counting-trap.md), then find tool-call blocks named `ToolSearch`. Searching the
   raw text overcounts by about 1.8x.
2. Estimate `F`, your deferred schemas' total tokens.
3. Saving: `F x (1.25 x sessions + 0.1 x (calls - sessions))`.
4. Cost: `1.15 x fetches x` the average `cache_creation_input_tokens` on the call after a fetch. The 1.15 is the
   write at 1.25x minus the 0.1x read it replaces.
