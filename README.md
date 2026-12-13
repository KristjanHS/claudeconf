# claudeconf

How I keep coding-agent output trustworthy: the rules, hooks, gates and review loop I run, in pieces you can copy.

[![Secret scan](https://github.com/KristjanHS/claudeconf/actions/workflows/gitleaks.yml/badge.svg)](https://github.com/KristjanHS/claudeconf/actions/workflows/gitleaks.yml)
[![Tests](https://github.com/KristjanHS/claudeconf/actions/workflows/tests.yml/badge.svg)](https://github.com/KristjanHS/claudeconf/actions/workflows/tests.yml)
[![OpenSSF Scorecard](https://api.securityscorecards.dev/projects/github.com/KristjanHS/claudeconf/badge)](https://scorecard.dev/viewer/?uri=github.com/KristjanHS/claudeconf)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

[Delivery process](docs/delivery-process.md) · [Catalog](docs/catalog.md) · [Adopt](ADOPT.md) · [Changelog](CHANGELOG.md)

```
  plan ──► execute ──► independent review ──► gates ──► commit
    ▲                                                     │
    └──────────── what the session learned ◄──────────────┘
```

Work starts from a written plan, cut into stages that each end in a commit. Critical and Important review
findings are fixed before a stage counts as done. The gates run every time; the agent doesn't get to choose.
Full write-up: [A safe, repeatable way to deliver with coding agents](https://kristjanhs.github.io/notes/delivery-process/)

**▶ Talk:** [If I don't read the code my agents write, what makes it trustworthy?](https://kristjanhs.github.io/talks/agentic-delivery-meetup/) (22 slides)

Every change I make with a coding agent passes a second agent's review before it ships. A `code-reviewer`
agent reads the finished diff in a fresh context, without the reasoning that produced it, and asks for
proof that each new check can fail. Agents do the typing; I decide how it is checked.

The rest of the config backs that loop. Rules say what good looks like and stay out of the prompt until
Claude touches a file they apply to. Hooks block destructive commands and flag bloated docs. A budget
hook tells a long run to wrap up before the context window fills.

It assumes you already use Claude Code. The plan-and-review loop [installs as a plugin](#install-the-loop-as-a-plugin);
everything else you copy into `~/.claude/` by hand. The [delivery process](docs/delivery-process.md) shows how the pieces connect.

## Quick start

Start with the reviewer. It is one Markdown file that defines a Claude Code subagent:

```sh
git clone https://github.com/KristjanHS/claudeconf
mkdir -p ~/.claude/agents
cp claudeconf/.claude/agents/code-reviewer.md ~/.claude/agents/code-reviewer.md
```

Then tell Claude when to call it, with a line in `~/.claude/CLAUDE.md`:

```markdown
- After each finished change, send the plan and the diff to the `code-reviewer` agent, and fix what it marks Critical or Important before moving on.
```

The file pins `model: opus`; change that line to review with another model.
[The delivery process](docs/delivery-process.md#the-loop) shows how the loop runs
here, and [ADOPT.md §7](ADOPT.md#7-rolling-it-out-to-a-team) how to try it with a team.

## Install the loop as a plugin

The `delivery-loop` plugin packages the loop itself. In a Claude Code session:

```
/plugin marketplace add KristjanHS/claudeconf
/plugin install delivery-loop@claudeconf
```

It adds:

- five skills: `/delivery-loop:mybrain` turns an idea into a plan, `/delivery-loop:impag` runs the plan a
  stage at a time, `/delivery-loop:qimpag` does the same after one round of questions,
  `/delivery-loop:finishing-a-development-branch` tests and merges the branch, and
  `/delivery-loop:brutal-honesty-review` critiques code, tests or claims
- the `delivery-loop:code-reviewer` agent that `impag` sends finished work to
- the [budget hook](#the-budget-governor), which runs after every tool call in every session, not only during
  `impag`, and needs `python3`; it keeps a small `.impag-budget-fired-*` marker file beside the transcript

It adds no rules, settings or memory layout. `impag` keeps its notes on what to do next in Claude Code's own
project memory folder, `~/.claude/projects/<project>/memory/project_state.md`. If you already copied the
budget hook into `settings.json`, remove one of the two or its notes can repeat.

To turn it all off, hook included: `/plugin disable delivery-loop@claudeconf`.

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
| On demand: rules + references | 243,798 bytes |
| Statusline budget window | 300,000 tokens |
| Budget soft bands | 120,000 / 150,000 / 175,000 tokens |
| Budget hard stop | 200,000 tokens |
| Skills | 22 |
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

More: [delivery process](docs/delivery-process.md), [measurements](docs/measurements/README.md), an [AI code-debt taxonomy](docs/ai-debt/README.md) and [what didn't work](docs/what-didnt-work.md).

## Costs and limits

- Every Bash call runs six hooks (four before, two after). Each took 26–54 ms across four runs of
  [`scripts/time-hooks.sh`](scripts/time-hooks.sh), mostly interpreter startup.
  A Python hook that crashes lets the call through. The destructive-command gate does block a risky-looking
  command it can't parse.
- Setup beyond the plugin is manual: 152 lines of hooks config to merge into `settings.json`, and a pytest suite
  to keep up.
- The bloat check warns when a Markdown write adds slop phrases, thin text or a new audit doc.
  Dense writing that's fine can still trip it. In a project with `docs/spec.md` or `.claude/rules/`
  it also blocks oversized edits and Bash writes to those docs, unless overridden.
- At its hard stop the budget hook tells Claude to wrap up, ready or not. Raise `HARD_STOP_TOKENS` or
  drop the hook if your tasks need more.
- If your sessions stay under 120k tokens, the budget hook never fires.

## Statusline and token budget

![Statusline filling toward the session's token budget](docs/statusline.gif)

Long Claude Code sessions get slow and expensive, and when the context window fills up, Claude compacts
it into a summary. Anything that only existed in the conversation is lost at that point. The statusline
shows how much of the session's token budget you've used, and needs `bash`, `jq` and `git`. It is one bash
script, short enough to read before you run it;
[`tests/test_statusline.py`](tests/test_statusline.py) pins its claims (no network, no writes, no escapes from data).

From the clone in [Quick start](#quick-start):

```sh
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
bugs above, and the [delivery process](docs/delivery-process.md#the-loop) walks through that loop. A new check ships with a red
demo: the line it guards is broken on purpose, and the check has to fail before it counts
([delivery process](docs/delivery-process.md)). The git hooks in [`hooks/`](hooks/) scan for secrets
and private paths at commit and push, and CI re-runs `make test` and gitleaks on the server ([Tests](#tests)).

**Where the history is.** Most files under `.claude/` are mirrored from a private source repo
([`sync-manifest.txt`](sync-manifest.txt) lists them), so much of their history here is `sync:` commits
rather than the individual changes and the reviews behind them.

## Built with it

<!-- agentic-portfolio:start -->
- [crash-dash](https://github.com/KristjanHS/crash-dash), a daily market-danger gauge, live ([app](https://crash-dash-pearl.vercel.app)). CI gates: CI, gitleaks, Scorecard supply-chain security
- [transcribe-offline](https://github.com/KristjanHS/transcribe-offline), offline Estonian and English speech-to-text. CI gates: ci, gitleaks, release, Scorecard supply-chain security
- [my-vector](https://github.com/KristjanHS/my-vector), a wire-pod fork. CI gates: Check, Docker, gitleaks, Scorecard supply-chain security
- [stt-faster](https://github.com/KristjanHS/stt-faster), offline speech-to-text with speaker labels. CI gates: CodeQL, Meta linters (workflows, YAML, Dockerfiles), CI, Security, Semgrep, Security scans (pip-audit + Trivy)
- [slide-pipeline](https://github.com/KristjanHS/slide-pipeline), Markdown and JSON content to PowerPoint decks. CI gates: gitleaks, Tests

CI gates: workflows triggered on push / pull_request / merge_group; schedule- or dispatch-only ops jobs excluded; one that runs only on push checks a change after it is pushed and cannot block it.
<!-- agentic-portfolio:end -->

[`scripts/agentic_stats.py`](scripts/agentic_stats.py) writes this list from each repo's workflow files.
Scorecard is the OpenSSF Scorecard check.

## Tests

`make test` runs shellcheck and ruff, the pytest suite, a private-path scan, a drift check of the
synced files against the source repo, and staleness checks on the measured-cost table and the CI-gate
lists. The drift and CI-gate checks skip when the source repo isn't on disk, and the CI-gate check
skips a listed repo that isn't checked out. CI runs `make test` on pushes to `main` and on pull
requests, and gitleaks on every push and pull request.

MIT licensed; parts adapted from other projects keep their own notices ([third-party notices](THIRD_PARTY_NOTICES.md)). Written by [Kristjan](https://github.com/KristjanHS).
