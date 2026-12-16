# What didn't work

Things I tried with coding agents that failed, and what I do now.

## A test suite the agent called complete

About a third of it was padding, such as a test that `len` returns a length. The tool's core lookup had been
broken since the first commit and no test touched it. A test now has to be able to fail on a real defect, and
the reviewer decides whether the suite covers what it claims.

## An ignore file the tool never read

I tried to keep secrets out of Claude's reads with a `.claudeignore` file, which Claude Code doesn't read. The
[request for it](https://github.com/anthropics/claude-code/issues/4160) is closed as completed, but the name
[wasn't in the program](../.claude/references/2026-04-11-context-optimization-research.md) when I checked. The same patterns work as `Read(...)` rules under `permissions.deny`.

## Believing the tool that said an edit landed

One editor's agent reported success on files it had never changed. I don't read diffs. I watch for tool errors
in the session and have the agent fix their root cause.

## The bundled multi-agent review

On one 183-line change with two planted bugs, Claude Code's `/code-review` and one fresh reviewer agent found the
same one; both missed the second, a race. `/code-review` used about 14x the tokens
([note](../.claude/references/subagent-dispatch.md#code-review-dispatch--evidence)), so I use the single reviewer.

## Trusting a written rule to hold

A banned-word list worked reliably only after it became a test, and after I broke that test on
purpose to see it go red. Anything that must hold gets a test or a hook.

## Asking for short comments

My first rules asked for one-line comments but set no hard limit, and the text kept growing. The
[rule](../.claude/rules/prose-budget.md) now caps each one at two lines. I haven't measured whether that holds.

## Blocking on writing style

My first [docs hook](../.claude/hooks/docs-bloat-gate.py) blocked slop words and thin text. One
banned word rejected a whole file, so the agent wrote it all again. Style checks now only warn, and I don't
know how often Claude acts on a warning.

## A health check that checked the config

It confirmed that hook files existed. What breaks is a hook that runs and silently does nothing, so I
removed it. A [test that runs the hook](../tests/test_impag_budget_check.py) and reads its output can catch that.

## Still open

I haven't measured whether a rule that loads on demand is followed better than the same line in `CLAUDE.md`.
