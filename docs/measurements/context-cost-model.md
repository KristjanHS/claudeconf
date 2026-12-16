# Where the cost of a Claude Code session goes

Shorter replies barely cut the bill: the prose you read is about 2.4% of it. Cache reads are the largest line
if every cache write is priced at the five-minute rate; at the one-hour rate, writes are. These are one developer's records on one project, so expect
your shares to differ.

## What to change

I projected the lever sizes; I didn't test them.

| Lever | Projected upside | Why |
|---|---|---|
| Batch independent tool calls into one request | ~16% of the bill | 84% of requests that used a tool used only one, and each re-reads the context and reasons again. Assumes just over a third can merge, which I didn't check |
| Load skills and tool schemas in the first turn | up to 6.5% | Loading them later seems to force a full cache re-write. 6.5% covers all of those, also after an idle gap, so the real gain is smaller |
| Cut 10k tokens from the startup prompt | 4.5% | It is re-read on every call |
| Have the agent ask its questions up front | ~1.6% | The five-minute cache expires when you answer late, and a small context is cheap to re-write |
| Shorten the assistant's replies | at most 2.4% | |

To watch this cost build up live, see the [statusline](https://github.com/KristjanHS/claudeconf#statusline-and-token-budget).

## The bill is three near-equal thirds

Every request sends the whole context again. The part already stored is a cache read, at 0.1x the input price.
New context is a cache write, at 1.25x in the five-minute cache and 2x in the one-hour cache. I priced all
writes at 1.25x, so with the one-hour cache they take a larger share than shown here.

| Line item | Share of cost |
|---|---|
| cache read | 35.1% |
| cache write | 32.6% |
| output | 30.0% |
| fresh input | 2.2% |

About 73% of output tokens are reasoning. Sub-agents aren't in these shares.

## A token costs about 2.6x its list price once it enters context

It is written to cache once at 1.25x, then re-read at 0.1x on every later call, in my sessions about 13 times on
average. Early reads cost more: a 10k-token file read with 30 calls to go costs 4.25x its list price. If a
sub-agent reads it and returns 500 tokens, the main session pays about a twentieth, plus the sub-agent's bill.

## What this does not show

- Whether a cheaper session does the same work.
- The output price for my exact model. I assumed 5x input.
- Why re-writes happen with the cache still warm. Loading a skill or schema coincided with them, but I ran no controlled test.

## Reproducing this

1. Read `~/.claude/projects/<project>/*.jsonl` and skip the `subagents/` folders.
2. Count each request once. [Summing every record overstated one session's total about 3.4x](usage-double-counting-trap.md).
3. Price the sums, in units of the base input price
   ([multipliers](https://platform.claude.com/docs/en/build-with-claude/prompt-caching)). `usage.cache_creation`
   splits the writes into five-minute and one-hour:

   ```
   cost = 0.1*cache_read + 1.25*cache_write_5m + 2.0*cache_write_1h + 1.0*input + 5.0*output
   ```

4. Take reasoning as output tokens minus visible text and tool calls. Its text isn't saved to disk.
5. To find full re-writes, look for cache reads that drop from one call to the next. A big write alone proves
   nothing: in a larger set of sessions, 87% were normal growth.
