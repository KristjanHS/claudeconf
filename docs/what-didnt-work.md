# What didn't work

Things I tried with coding agents that failed, and what I do now.

## A test suite the agent called complete

About a third of it was padding, such as a test that `len` returns a length. The tool's core lookup had been
broken since the first commit and no test touched it. A test now has to be able to fail on a real defect, and
the reviewer decides whether the suite covers what it claims.

## An ignore file the tool never read

I tried to keep secrets out of Claude's reads with a `.claudeignore` file. Claude Code
[never implemented it](https://github.com/anthropics/claude-code/issues/4160), so it did nothing. The same
patterns work as `Read(...)` rules under `permissions.deny`.

## Believing the tool that said an edit landed

One editor's agent reported success on files it had left untouched on disk. I check with something the agent
doesn't control: a diff, or my own terminal.

## The bundled multi-agent review

Claude Code's `/code-review` found no more than one fresh reviewer agent and used about 14x the tokens
([benchmark](../.claude/references/subagent-dispatch.md#code-review-dispatch--evidence)). I use the single reviewer. It was one benchmark, on my own changes.

## Trusting a written rule to hold

A banned-word list worked reliably only after the same list became a test, and after I broke that test on
purpose to see it go red. Anything that must hold gets a test or a hook.

## A three-line limit on comments

Three lines read as permission, and the text grew to fill them. The [limit](../.claude/rules/prose-budget.md) is now two.

## Blocking on writing style

My first [docs hook](../.claude/hooks/docs-bloat-gate.py) blocked slop words and thin text, and good dense writing
got blocked too. Style checks now only warn.

## A health check that checked the config

It confirmed that hook files existed. What breaks is a hook that runs and silently does nothing, so I removed the check.

## Still open

- I haven't measured whether a rule that loads on demand is followed better than the same line in `CLAUDE.md`.
- I don't know how often Claude acts on a warning.
