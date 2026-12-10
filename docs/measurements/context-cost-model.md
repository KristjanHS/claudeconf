# What a Claude Code session actually costs: a measured model

Developers are poor judges of what AI tooling does for them. In METR's 2025 randomized trial,
experienced open-source developers were 19% slower with AI tools while believing they were 20% faster
([METR](https://metr.org/blog/2025-07-10-early-2025-ai-experienced-os-dev-study/)). DORA's 2025 report
finds that AI mostly amplifies the process quality a team already has
([DORA](https://dora.dev/research/2025/dora-report/)). I had the same problem with cost. I held firm beliefs
about where my agent spend went, and the usage records said most of them were wrong. This page shows what
the records say and how I got it, so you can run the method on your own sessions and don't have to
trust mine.

This page gives ratios and per-request figures.

## What I measured

Claude Code writes a JSONL transcript per session under `~/.claude/projects/<project>/`. Each assistant
record carries the API's `usage` object: fresh input tokens, cache-read tokens, cache-write tokens and
output tokens. I parsed a sample of sessions from one project, deduplicated the records down to real
API calls, and priced each token class with the public multipliers.

Cost is in units of `P`, the base input price per token, so the shares hold whatever the price level:

```
cost = 0.1*cache_read + 1.25*cache_creation + 1.0*input + 5.0*output
```

| Token class | Multiplier vs base input `P` |
|---|---|
| cache read (hit) | 0.1x |
| cache write, 5-minute TTL | 1.25x |
| cache write, 1-hour TTL | 2x |
| fresh input | 1x |
| output | 5x |

The multipliers come from Anthropic's [prompt caching](https://platform.claude.com/docs/en/build-with-claude/prompt-caching)
and [pricing](https://platform.claude.com/docs/en/about-claude/pricing) pages. `input_tokens` counts
tokens neither read from nor written to cache, so `input + cache_read + cache_creation` is the full
context sent on that call. The cache TTL is 5 minutes and every hit refreshes it.

## Measurement traps

These invalidated my first three passes. Check for them before you trust any number, including mine.

1. **Usage is copied onto every content-block record.** Claude Code writes one record per content block
   (thinking, text, each tool call), and each record carries a full copy of the same `usage` object. In
   one session, 173 assistant records were 51 real API calls. Summing per record inflates calls and
   tokens about 3.4x. Dedupe by `requestId`, falling back to `message.id`. Details in
   [usage-double-counting-trap.md](usage-double-counting-trap.md).
2. **Content is split across those records.** It isn't duplicated, so summing block content is safe. Only
   `usage` is duplicated. Get this backwards and you make the opposite error.
3. **Reasoning is not on disk.** Thinking blocks are saved with an empty text field and only a
   signature. Every thinking block I checked held zero characters, yet reasoning is 73% of reported
   output tokens. So never estimate output cost from transcript text.
4. **Large tool results are offloaded** to a `tool-results/` folder next to the session. The inline
   block is a pointer.
5. **Sub-agent transcripts live in a `subagents/` folder.** The parent transcript doesn't contain them.
6. **A big cache write is usually growth and doesn't mean the cache was invalidated.** The first few
   turns build the cached prefix, so a cache write larger than the cache read is normal there. A real
   invalidation is the cache read dropping against the previous turn. On a larger set of sessions, a
   naive "cache write over 20k tokens" filter flagged events of which 87% were accumulation. Real
   invalidations ran at 0.36 per session. Gate on falling cache reads, or you'll find a churn problem
   that isn't there.

## Findings

### The bill is three near-equal thirds

Across the deduplicated calls, the average context was 84,022 tokens per call. The median session
started at 31,711 tokens of context and peaked at 131,482.

| Line item | Share of cost |
|---|---|
| cache read | 35.1% |
| cache write | 32.6% |
| output | 30.0% |
| fresh input | 2.2% |

Cache reads are about 92% of the context tokens sent, but they bill at a tenth. That makes them the largest
single line without making them dominant. I had believed cache reads were the dominant cost, and I
was wrong.

### A token costs about 2.6x its list price once it enters context

A token entering context is written once at 1.25P and re-read at 0.1P on every later call:

```
cost(token entering at call t of N) = 1.25 + 0.1 * (N - t)
```

After 12.5 later calls the accumulated reads cost more than the write. In my sessions the ratio of
tokens read to tokens written was about 13.4, so the average entering token cost about 2.6P.

Take a 10k-token file read with 30 calls remaining. It costs 12.5k + 30k = 42.5k P, which is
4.25x base input. The same read delegated to a sub-agent that returns a roughly 500-token conclusion
costs the parent about 2k P. That's about a 20x reduction for the parent context.

### Output is 30% of the bill, and most of it is reasoning

| Component | Share of output tokens | Share of total bill |
|---|---|---|
| thinking (not persisted) | 73% | ~22% |
| tool call inputs | 19% | ~5.5% |
| prose | 8% | ~2.4% |

Tool call input size by tool: `Edit` 282 tokens per call, `Bash` 138, `Write` 1,263.

Two things follow from this. Trimming the assistant's prose can save at most about 2.4% of the bill. And
every API call regenerates reasoning, about 980 output tokens per call on average, so call count is
expensive beyond the context re-read.

### Most calls carry one tool

84% of tool-bearing calls carried exactly one tool call. The rest averaged 2.9. One avoided API call
saves the context re-read (0.1 x 84,022, about 8.4k P) plus the regenerated reasoning (about 980 output
tokens x 5, about 4.9k P): roughly 13.3k P per avoided call.

Not every call can be merged. An edit after a read depends on the read. If a bit over a third of the
single-tool calls were merged into neighbours, the saving would be about 16% of the bill.

### Cold cache re-writes are 6.5% of the bill, and idling is not the main cause

A cold re-write is a call with zero cache read and a large cache write. The whole prefix is paid at 1.25x
instead of 0.1x, a 12.5x penalty. These events were 6.5% of the bill.

About one in six of these events followed an idle gap longer than the 5-minute TTL. Those were about
1.6% of the bill. The rest happened with the cache warm. They coincided with something changing the
prefix mid-session: a tool-schema fetch (`ToolSearch`), a skill body being injected, or a skill or
agent listing attachment. The worst single event re-wrote about 2.5x the median session peak, in a
session that loaded a skill of roughly 200k tokens.

Loading a skill or tool schema mid-session invalidated the cached prefix more reliably than idling did.

### Where you pause matters more than whether you pause

An expired prefix costs `context x (1.25 - 0.1)`, so the price of a pause scales with context size.

| Pause at | Cold re-write cost |
|---|---|
| 40k context (questions asked up front) | ~46k P |
| 200k context (approval after a long run) | ~230k P |

A questions-first round in my setup costs about 8k tokens. TTL expiry overall is about 1.6% of the
bill. It's real and cheap to avoid, but it's no reason to restructure anything.

### The startup floor is 14% of the bill

The startup prefix (system prompt, tool definitions, instruction files, memory, skill listing) is
re-read on every call. At a median of 31,711 tokens that's about 14% of the bill. Trimming 10k tokens
off it saves about 4.5%. Rough composition of mine: instruction file ~3.9k, auto-memory ~2.7k, skill
listing ~4.5k, the remainder system prompt and tool definitions.

The tool-search setting moves the floor. With `ENABLE_TOOL_SEARCH=true`, core tools stay resident
(system tools about 13k tokens) and heavy schemas are deferred. With `=auto`, they were loaded up front:
system tools about 37k, and the median cold baseline went from about 30k to about 57k. That's roughly
24k more floor on every call. Cache re-writes per session didn't improve (5.4 before, 6.4 after;
mostly accumulation, as counted by the naive filter), so I reverted it. See [deferred-tools-net-measurement.md](deferred-tools-net-measurement.md).

## Ranked levers

| Lever | Measured upside | Notes |
|---|---|---|
| Batch independent tool calls into one request | ~16% of the bill | Saves the re-read and the regenerated reasoning |
| Keep big reads out of the main loop | ~20x per instance | A sub-agent returns a conclusion, not the file |
| Load skills and tool schemas in the first turn | up to 6.5% | Avoids cold prefix re-writes |
| Trim the startup floor by 10k tokens | 4.5% | Instruction files, memory, skill listing |
| `ENABLE_TOOL_SEARCH=true`, not `auto` | about 24k of floor; share of the bill not separately measured | `auto` front-loads heavy schemas |
| Compact or clear at sub-task boundaries | large, depends on session shape | Caps the `0.1 x context x calls` tail; not quantified |
| Ask the human early, while context is small | ~1.6% | Cheap, so do it anyway |
| Prefer `Edit` over whole-file `Write` | ~1.3% | Real per call (282 vs 1,263 tokens), small in aggregate |
| Trim assistant prose | at most 2.4% | Not a lever |

Batching beats prose trimming by roughly an order of magnitude. I had expected the opposite.

## What this does not show

- **It is one developer, one configuration, one project's sessions.** The shares depend on my mix of
  long agentic runs, my instruction files and my tools. Yours will differ. The method transfers, and
  the percentages may not.
- **It says nothing about productivity or quality.** This is a cost model. It doesn't show that a
  cheaper session produces the same work, or better work. Nothing here answers the METR question.
- **I projected the lever sizes; I didn't test them.** The 16% for batching is arithmetic on the
  measured per-call cost and an assumed share of mergeable calls. I didn't run matched sessions with
  and without batching. The 20x for delegation is a worked example and ignores the sub-agent's own
  bill, which is real: see [subagent-delegation-findings.md](subagent-delegation-findings.md).
- **The output multiplier is assumed.** The 5x figure is the standard 1:5 input-to-output price ratio,
  and I didn't verify it for the specific model I ran. Every share above depends on that ratio. None
  depends on the absolute price level.
- **The cause of warm-cache re-writes is observational.** I attribute them to prefix mutation because
  of what the sessions were doing at the time. I didn't isolate it with a controlled test.
- **Some figures come from different samples.** The invalidation rate and the tool-search comparison
  were measured on larger or later sets of sessions than the bill breakdown.
- **Reasoning cost can only be read from `usage`.** The text isn't on disk, so I can't say what the
  reasoning was spent on.
- **Sub-agent spend is not in these shares.** Sub-agent transcripts sit in a separate folder and
  weren't part of the bill breakdown.

## Reproducing this

The analysis script I used is in my private config and isn't published, but the method is short enough
to rebuild. (This repo's [`scripts/context_cost.py`](../../scripts/context_cost.py) is a different thing:
it sizes the static instruction files for the README and doesn't read transcripts.)

1. Find your transcripts: `~/.claude/projects/<project>/*.jsonl`. Skip the `subagents/` folders unless
   you want to price sub-agents separately.
2. Deduplicate by request. The whole analysis hinges on this step:

```python
import json

seen = set()
for line in open(transcript):
    e = json.loads(line)
    if e.get("type") != "assistant":
        continue
    u = (e.get("message") or {}).get("usage")
    if not u:
        continue
    k = e.get("requestId") or e["message"]["id"]
    if k in seen:
        continue          # duplicate record for the same API call
    seen.add(k)
    # accumulate u["cache_read_input_tokens"], u["cache_creation_input_tokens"],
    #            u["input_tokens"], u["output_tokens"]
```

3. Price the four sums with the formula at the top. Divide each line by the total for the shares.
4. Floor and peak: per session, take `input + cache_read + cache_creation` on the first call and the
   maximum over all calls. Report medians.
5. Re-read ratio: total cache-read tokens divided by total cache-write tokens.
6. Output composition: you can't get thinking from text. Estimate tool-input and prose tokens from the
   block content and treat the remainder of `output_tokens` as reasoning.
7. Batching: per deduplicated call, count the tool-call blocks across all records sharing that request
   id. Report the share of tool-bearing calls with exactly one.
8. Cold re-writes: flag calls where cache read is zero and cache write is large. Compare the timestamp
   gap to the previous call against the 5-minute TTL to split idle expiry from warm-cache events.
9. Invalidations in general: flag calls where cache read falls against the previous call. Don't flag
   on cache-write size alone.

If your shares come out far from mine, treat that as a finding, but check trap 1 first.
