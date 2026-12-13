# The trap: summing usage records inflates token totals about 3.4x

Claude Code writes one transcript record per content block (thinking, text, each tool call), and every record
repeats the whole request's `usage`. In the session where I caught it, 173 records were 51 API calls.

Count each `requestId` once, falling back to `message.id`. The factor is the average number of blocks per
call, so yours will differ.

Only `usage` is repeated. The content itself is split across the records, so don't dedupe that.

## Check your own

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

If `records` equals `calls`, your transcripts are fine. Try the same check on any cost tool that reads them.
