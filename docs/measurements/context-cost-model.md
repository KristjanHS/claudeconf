# What a Claude Code session actually costs

I thought cache reads dominated my bill and that shorter replies would cut it. My usage records said
otherwise. This is one developer on one project, so expect your shares to differ.

## The bill is three near-equal thirds

| Line item | Share of cost |
|---|---|
| cache read | 35.1% |
| cache write | 32.6% |
| output | 30.0% |
| fresh input | 2.2% |

About 73% of output tokens are reasoning. The prose you read is about 2.4% of the bill.

## A token costs about 2.6x its list price once it enters context

It is written to cache once at 1.25x the input price, then re-read at 0.1x on every later call. A 10k-token
file read with 30 calls to go costs 4.25x its list price. Have a sub-agent read it and return 500 tokens, and the main
session pays about a twentieth, plus the sub-agent's own bill.

## What to change

| Lever | Upside | Why |
|---|---|---|
| Batch independent tool calls into one request | ~16% of the bill | 84% of requests that used a tool used only one, and each request re-reads the context. Assumes just over a third of those can merge |
| Load skills and tool schemas in the first turn | up to 6.5% | Loading them later can force a full cache re-write. The 6.5% is all such re-writes, idle ones included |
| Cut 10k tokens from the startup prompt | 4.5% | It is re-read on every call |
| Have the agent ask its questions up front | ~1.6% | The cache expires after 5 idle minutes, and a small context is cheap to re-write |
| Shorten the assistant's replies | at most 2.4% | |

I projected the lever sizes; I didn't test them.

## What this does not show

- Whether a cheaper session does the same work, or better work.
- Sub-agent spend, which sits in separate transcripts and isn't in these shares.
- The output price for my exact model. I assumed the standard 5x input.
- Why re-writes happen with the cache still warm. Loading a skill or schema coincided with them; I ran no controlled test.

## Reproducing this

1. Read `~/.claude/projects/<project>/*.jsonl` and skip the `subagents/` folders.
2. Count each request once. [Summing every record overstates the total about 3.4x](usage-double-counting-trap.md).
3. Price the four sums, in units of the base input price
   ([multipliers](https://platform.claude.com/docs/en/build-with-claude/prompt-caching)):

   ```
   cost = 0.1*cache_read + 1.25*cache_creation + 1.0*input + 5.0*output
   ```

4. Take reasoning as output tokens minus the visible text and tool calls. Its text isn't saved to disk.
5. To find cache invalidations, look for cache reads that fall between calls. In a larger sample, 87% of big cache
   writes were normal growth.
