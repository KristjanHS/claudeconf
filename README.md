# claudeconf

How I keep coding-agent output trustworthy: the rules, hooks, gates and review loop I run, in pieces you can copy.

[![Secret scan](https://github.com/KristjanHS/claudeconf/actions/workflows/gitleaks.yml/badge.svg)](https://github.com/KristjanHS/claudeconf/actions/workflows/gitleaks.yml)
[![Tests](https://github.com/KristjanHS/claudeconf/actions/workflows/tests.yml/badge.svg)](https://github.com/KristjanHS/claudeconf/actions/workflows/tests.yml)
[![OpenSSF Scorecard](https://api.securityscorecards.dev/projects/github.com/KristjanHS/claudeconf/badge)](https://scorecard.dev/viewer/?uri=github.com/KristjanHS/claudeconf)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

[System](docs/system.md) · [Catalog](docs/catalog.md) · [Adopt](ADOPT.md) · [Changelog](CHANGELOG.md)

![Statusline filling toward the session's token budget](docs/statusline.gif)

Long Claude Code sessions get slow and expensive, and when the context window fills up, Claude compacts
it into a summary. Anything that only existed in the conversation is lost at that point.

I use this config to push that moment back. Rules stay out of the prompt until Claude touches a file
they apply to. Hooks catch destructive commands and bloated docs. A separate reviewer agent reads every
finished change, and a budget hook tells a long run to wrap up before the window overflows.

It assumes you already use Claude Code. Nothing installs itself, so you copy what you want into
`~/.claude/` by hand. [docs/system.md](docs/system.md) shows how the pieces connect and the mistakes behind
each one.

## Quick start

Start with the statusline from the GIF. It shows how much of the session's token budget you've used,
and needs `bash`, `jq` and `git`. The statusline is one bash script, short enough to read before you run it;
[`tests/test_statusline.py`](tests/test_statusline.py) pins its claims (no network, no writes, no escapes from data).

```sh
git clone https://github.com/KristjanHS/claudeconf
cp claudeconf/.claude/statusline.sh ~/.claude/statusline.sh
chmod +x ~/.claude/statusline.sh
```

Then add the `statusLine` entry to `~/.claude/settings.json`:

```json
"statusLine": { "type": "command", "command": "~/.claude/statusline.sh", "padding": 0 }
```

If the line comes up blank, or you want different thresholds, see
[ADOPT.md §4](ADOPT.md#4-statusline).

The statusline only shows the number. The [budget governor](#the-budget-governor) acts on it, and it's
one file plus a `settings.json` entry ([ADOPT.md §3](ADOPT.md#3-runtime-hooks)).

## What's in it

| Group | What it does |
|---|---|
| Rules | Topic rules that load only when you touch a matching file, so `CLAUDE.md` stays small |
| References | Long checklists Claude reads only when `CLAUDE.md` points it there |
| Hooks | Snapshot before compaction and restore after it; block destructive shell commands; keep slow tests out of the default suite; hold the lint count |
| Review loop | A `code-reviewer` agent that reviews each finished change in a fresh context, plus model pins for the built-in agents |
| Skills | Context cleanup (`condense`, `de-bloat`), a plan executor (`impag`), debugging, testing, design and critique |
| Budget | A hook that tells a long run to wrap up, a bloat check on Markdown writes, and the statusline |

[docs/catalog.md](docs/catalog.md) lists every piece with how it works and what it costs.

## What's measured

Of this repo's files, only `CLAUDE.md` and the one-line skill descriptions load on every turn. Rules and references load when a matching file or pointer
fires. The table is generated from the repo, and `make test` fails when it goes stale.

<!-- context-cost:start -->
| Metric | Value |
|---|---|
| Always loaded: `CLAUDE.md` | 2,872 bytes (~718 tokens) |
| Path-gated rules | 9 |
| References | 23 |
| On demand: rules + references | 241,493 bytes |
| Statusline budget window | 300,000 tokens |
| Budget soft bands | 120,000 / 150,000 / 175,000 tokens |
| Budget hard stop | 200,000 tokens |
| Skills | 27 |
| Hooks | 12 |

Regenerate: `python3 scripts/context_cost.py --readme README.md`
<!-- context-cost:end -->

What a session costs, what the levers buy and how agent commits turned out, as ratios copied from the
linked pages. `make test` fails if a page stops stating its figure. The outcome rows come from the git
history of this repo and the three projects built with it; I don't measure delivery speed or defect rates.

| Cost, lever or outcome | Figure | Source |
|---|---|---|
| Share of the bill that is cache reads | 35.1% | [cost model](docs/measurements/context-cost-model.md) |
| A token once it enters context, vs its list price | ~2.6x | [cost model](docs/measurements/context-cost-model.md) |
| Summing usage per record instead of per request | inflates totals ~3.4x | [double-counting trap](docs/measurements/usage-double-counting-trap.md) |
| Deferred tool schemas: saving vs cache penalty | at least ~6x at the central footprint estimate (range ~2.5x–10x) | [deferred tools](docs/measurements/deferred-tools-net-measurement.md) |
| Batching independent tool calls (projected, not tested) | ~16% of the bill | [cost model](docs/measurements/context-cost-model.md) |
| Bundled `/code-review` vs a plain fresh reviewer | no more findings, ~14× the tokens | [delivery process](docs/delivery-process.md#what-is-measured) |
| Agent commits later reverted, per repo | 0–1% | [outcomes](docs/measurements/outcomes.md) |
| Agent commits that fix a review finding, per repo | 1–17% | [outcomes](docs/measurements/outcomes.md) |

More: [delivery process](docs/delivery-process.md), [guardrails](docs/guardrails.md), [measurements](docs/measurements/README.md), an [AI code-debt taxonomy](docs/ai-debt/README.md) and [what didn't work](docs/what-didnt-work.md).

## Costs and limits

- Every Bash call runs six hooks (four before, two after). Each took 26–54 ms across four runs of
  [`scripts/time-hooks.sh`](scripts/time-hooks.sh), mostly interpreter startup.
  Internal errors exit 0, except in the destructive-command gate, which blocks a command it can't parse.
- Setup is manual: 152 lines of hooks config to merge into `settings.json`, and a pytest suite
  to keep up.
- The bloat check warns when a Markdown write adds slop phrases, thin text or a new audit doc.
  Dense writing that's fine can still trip it. In a project with `docs/spec.md` or `.claude/rules/`
  it also blocks oversized edits and Bash writes to those docs, unless overridden.
- At its hard stop the budget hook tells Claude to wrap up, ready or not. Raise `HARD_STOP_TOKENS` or
  drop the hook if your tasks need more.
- If your sessions stay under 120k tokens, the budget hook never fires.

## The budget governor

After each commit (and after any Bash call once the transcript is large), `impag-budget-check.py` reads
the exact token count from the transcript. Below the first soft band it says nothing. Each soft band
gets a one-line FYI, and the hard stop injects an instruction to this effect:

```
WRAP UP: do not start a new task. Finish what's in flight, save any remaining
tasks to project state, then review the code and close the branch, and record
the retro as owed for the next session rather than running it at this context.
```

When it has fired, Claude committed what it was working on, wrote the leftover tasks to a notes file
and stopped, so the next session picked up from a commit. More in
[.claude/hooks/README.md](.claude/hooks/README.md).

## How it was built

**What agents wrote.** I built this repo with Claude Code, running written plans a stage at a time.
Some of what the agent got wrong was in the checks themselves, like a leak gate that printed "no leakage"
and exited 0 when git failed ([`2ad3e5a`](https://github.com/KristjanHS/claudeconf/commit/2ad3e5a))
and a doc-link checker that missed slug and code-fence cases ([`e88574e`](https://github.com/KristjanHS/claudeconf/commit/e88574e)).

**What a human verified.** Mostly decisions, not output. The plans record my rulings on scope and
wording ([example](docs/plans/archive/2026-11-25-docs-trim.md)), and that plan also has me eyeball the
statusline GIF. Checking the output is the job of the gates and the reviewer agent below.

**How it is checked.** Each stage's commits go to a fresh reviewer that reads the diff but not the
reasoning behind it, a setup picked from a
[benchmark](.claude/references/subagent-dispatch.md#code-review-dispatch--evidence). Review caught both
bugs above, and [docs/system.md](docs/system.md) walks through that loop. A new check ships with a red
demo: the line it guards is broken on purpose, and the check has to fail before it counts
([delivery process](docs/delivery-process.md)). The git hooks in [`hooks/`](hooks/) scan for secrets
and private paths at commit and push, and CI re-runs `make test` and gitleaks on the server ([Tests](#tests)).

## Built with it

- [crash-dash](https://github.com/KristjanHS/crash-dash), a daily market-danger gauge, live ([app](https://crash-dash-pearl.vercel.app))
- [transcribe-offline](https://github.com/KristjanHS/transcribe-offline) (51 tests, 11 releases)
- [my-vector](https://github.com/KristjanHS/my-vector), a wire-pod fork (648 tests added)
- [stt-faster](https://github.com/KristjanHS/stt-faster) (469 tests, 9 releases)
- [slide-pipeline](https://github.com/KristjanHS/slide-pipeline), Markdown and JSON content to PowerPoint decks

Tests are a static count of `def test_` and `func Test` at HEAD, counted by
[`scripts/agentic_stats.py`](scripts/agentic_stats.py). Releases are release tags (`v*` tags, minus tags with no published release).

## Tests

`make test` runs shellcheck and ruff, the pytest suite, a private-path scan, a drift check of the
synced files against the source repo, and a staleness check on the measured-cost table. The drift
check skips when the source repo isn't on disk. CI runs `make test` on pushes to `main` and on pull
requests, and gitleaks on every push and pull request.

MIT licensed. Written by [Kristjan](https://github.com/KristjanHS).
