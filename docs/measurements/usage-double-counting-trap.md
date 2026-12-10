# The trap: summing usage records inflates token totals about 3.4x

If you add up the `usage` objects in a Claude Code transcript record by record, you overcount. In the
session where I caught it, 173 assistant records were 51 real API calls. That's a factor of about 3.4
on both call count and tokens.

## Why

Claude Code writes one JSONL record per content block: one for thinking, one for text, one for each
tool call. Every one of those records carries a full copy of the same `usage` object from the API
response. One API call that thinks, writes a sentence and calls two tools becomes four records with
four identical usage objects.

The factor isn't a constant. It's the average number of content blocks per call, so it moves with
how your sessions run. Mine was about 3.4 in that session.

## The fix

Dedupe by `requestId`, falling back to `message.id` when it's missing, and count each request's usage
once.

## The opposite trap

The block content is split across those records and isn't duplicated, so summing content lengths per
record is correct. Only `usage` is copied. If you dedupe content the same way you dedupe usage, you
undercount the content instead.

## Check it yourself

Run this on any transcript under `~/.claude/projects/<project>/`:

```python
import json, sys

records, seen, naive, deduped = 0, set(), 0, 0
for line in open(sys.argv[1]):
    e = json.loads(line)
    if e.get("type") != "assistant":
        continue
    u = (e.get("message") or {}).get("usage")
    if not u:
        continue
    ctx = (u.get("input_tokens", 0) + u.get("cache_read_input_tokens", 0)
           + u.get("cache_creation_input_tokens", 0))
    records += 1
    naive += ctx
    k = e.get("requestId") or e["message"]["id"]
    if k not in seen:
        seen.add(k)
        deduped += ctx

print(f"records={records} calls={len(seen)} inflation={naive / max(deduped, 1):.2f}x")
```

If `records` equals `calls`, the trap doesn't apply to your transcripts. If `records` is larger,
anything that sums usage per record overstates your spend by the printed factor.

## Why it matters

Every share and ratio in [context-cost-model.md](context-cost-model.md) depends on this step. Any
cost tool that reads these transcripts is worth checking the same way.
