# The trap: summing usage records inflated token totals about 3.4x in one session

This is about totals you add up yourself from Claude Code's transcripts, not your invoice.

Claude Code writes one record per content block (thinking, text, each tool call), and each repeats the whole
request's `usage`. In that session, 173 records were 51 API calls.

Count each `requestId` once, falling back to `message.id`. The factor is roughly the number of blocks per call,
so yours will differ. Don't dedupe the content: it is split across the records, not repeated.

## Check your own

Run this on a transcript from `~/.claude/projects/<project>/`. It compares input and cache tokens, not output:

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

If `records` equals `calls`, a plain sum is safe.
