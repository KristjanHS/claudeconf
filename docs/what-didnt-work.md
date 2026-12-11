# What didn't work

Things I tried with coding agents that failed, why they failed, and what I use now. Most of the
pieces in this repo exist because something on this page went wrong first. Where I measured
something, the number is given; where I didn't, there is none.

## An ignore file the tool never read

I kept a `.claudeignore` file to keep secrets and noise out of Claude's reads. It sat in the repo and
looked like a control, but Claude Code never implemented it
([anthropics/claude-code#4160](https://github.com/anthropics/claude-code/issues/4160)), so its
patterns did nothing.

Now: the same patterns are `Read(...)` rules under `permissions.deny` in my settings, which the tool
does enforce. The published [`settings.json`](../.claude/settings.json) ships that list empty; the
patterns are yours to add.

## Trusting the tool's report that an edit landed

In one editor agent, the edit tool reported success on files it had left untouched on disk, and its
shell tool returned `exit -1` with no output for every command. The tool told me what it had done,
and the disk said otherwise.

Now: I treat "did that edit land" as a question only something outside the agent can answer: a diff,
the file's modification time, a terminal the agent doesn't own. The
[`code-reviewer`](../.claude/agents/code-reviewer.md) agent asks for proof that a new check can fail.

## Assuming the tools kept usage receipts

I wanted to compare what each coding tool had cost me, and assumed the logs would say. They didn't.
**Cursor's local records price only 4.86% of its message bubbles, all of them assistant turns**, so
any total built from them is a floor. Copilot Chat wrote no token field at all. Only Claude Code
writes enough per-session state to answer the question, and it prunes old transcripts.

Now: every figure in [measurements](measurements/README.md) comes from Claude Code transcripts only,
stated as ratios.

## Summing usage per record

My first cost totals added up the usage field on every transcript record. Claude Code writes one
record per content block, and each carries a full copy of the same request's usage. In the session
where I caught it, **summing per record inflated totals about 3.4x**. The factor moves with how many
blocks a request has.

Now: dedupe by request id before adding anything up. Method and fix are in the
[double-counting trap](measurements/usage-double-counting-trap.md).

## Typing the same correction in chat

I told the agent to keep comments and docs short, in chat, again and again. It held for the rest of a
session and nothing carried into the next. When I put the rule in a file, my first cap was three lines
per unit, and **three lines read as permission rather than a cap**: the text that mattered grew to
fill it.

Now: [`prose-budget.md`](../.claude/rules/prose-budget.md) is a path-gated rule with a two-line cap.
It loads itself before the first token is written, in every project whose files match.

## Constraints in `CLAUDE.md`, and a rule as the only enforcement

I wrote file-specific constraints into `CLAUDE.md`. That file loads on every session, so every
constraint was paid for on every turn, including sessions that never touched the files it was about.
Moving them behind a `paths:` gate removed them from those sessions.

The second mistake was trusting the rule alone. A rule is a request. A banned-word list only became
reliable once the same list existed as a check in the test suite, and only after I broke that check
on purpose and saw it go red.

Now: rules carry `paths:` frontmatter ([catalog](catalog.md#rules)); anything that must hold also
gets a test or a hook.

## A health check that checked config, not behaviour

My first session-start check validated the whole hook setup before any work began. It could confirm
a hook file existed and was executable, which is never what breaks. What breaks is a hook that runs
and silently does nothing. I took it out.

Now: [`session-start-health.py`](../.claude/hooks/session-start-health.py) only warns about things it
can actually observe, such as a memory index close to being cut off.

## A docs gate that blocked on style

The first [`docs-bloat-gate.py`](../.claude/hooks/docs-bloat-gate.py) blocked writes that tripped its
slop-word and density signals. Dense text that was fine got blocked along with the filler. Neither signal can
tell the two apart.

Now: anything that judges wording only warns. Only the size cap still blocks, and it has an override
comment.

## Reading the whole transcript on every tool call

The [budget hook](../.claude/hooks/impag-budget-check.py) first read the full transcript to find the
current context size, after every tool call, on files that grow to many megabytes. Its first re-nag
was keyed to commits, and sub-agents rarely commit, so for them it almost never fired.

Now: it reads only the last 64 KB, where the latest usage figure sits, and skips the read on
transcripts too small to matter. Sub-agents get their own bands and a re-nag every 15k tokens of
further growth.

## A test suite the agent called complete

An agent wrote what it called a full test suite for a small CLI of mine. **About a third of it was
padding**: tests that `len` returns a length, that a dataclass has its defaults. Ten tests of one
function came down to three. Meanwhile the tool's core lookup was broken from the first commit, and
nothing in the suite exercised it.

Now: a test has to be able to fail on a real defect before it stays, and the reviewer pass, not the
author, decides whether the suite covers what it claims.

## A copy of a value in every place that documents it

In one project, tuning thresholds lived in the registry that owns them and also in docblocks, test
fixtures, mocks and plan prose. Every retune became a grep-and-replace sweep, and the copies I missed
were found by review, not by anything failing. Each copy was written for a good reason; a docblock
naming the current value reads better, right up to the moment it is wrong.

Now: one owner per value. Everything else names where the value lives instead of restating it.

## The bundled multi-agent code review

I tried Claude Code's bundled `/code-review` as the default review step. **It found no more than a
plain fresh reviewer sub-agent and used about 14x the tokens.**

Now: every finished change gets one fresh [`code-reviewer`](../.claude/agents/code-reviewer.md)
sub-agent. The [evidence](../.claude/references/subagent-dispatch.md#code-review-dispatch--evidence)
has the comparison.

## Open questions

- I haven't measured whether a path-gated rule changes behaviour more than the same line in
  `CLAUDE.md`. The case I can make for it is cost, not compliance.
- I don't know how often Claude acts on a warning-only gate. The docs gate logs its warnings, but I
  haven't counted what happened after them.
- The review comparison is one benchmark on my own changes. A different kind of codebase could come
  out differently.
