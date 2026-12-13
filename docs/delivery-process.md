# A safe, repeatable way to deliver with coding agents

Agent output can look done when it isn't. Code passes the tests the agent wrote for itself, or a check
reports green because it can't fail. In the loop I run, a fresh agent reviews each finished stage, and a
new check counts only after it has been seen to fail.

**▶ Talk:** [If I don't read the code my agents write, what makes it trustworthy?](https://kristjanhs.github.io/talks/agentic-delivery-meetup/) (22 slides)

## The loop

```
  plan ──► execute ──► independent review ──► gates ──► commit
    ▲                                                     │
    └──────────── what the session learned ◄──────────────┘
```

1. **Plan.** Work starts from a written plan, cut into stages that each end in a commit.
2. **Execute.** An agent builds [one stage at a time](../.claude/skills/impag/SKILL.md). Changed files are
   checked against the plan's scope before the commit.
3. **Review.** The full test suite runs, then a [fresh reviewer](../.claude/agents/code-reviewer.md) gets the
   plan and the commits but none of the author's reasoning. Critical and Important findings are fixed before
   the stage counts as done.
4. **Gates.** Claude Code hooks, git hooks and CI run every time. The agent doesn't get to choose.
5. **Commit.** A rejected commit means fixing the cause. Past 200k tokens of context, a
   [hook](../.claude/hooks/impag-budget-check.py) tells the run to wrap up.

Here is why a check has to be seen to fail: a leak scanner of mine printed "no leakage" and exited 0 when git
itself had failed ([fix](https://github.com/KristjanHS/claudeconf/commit/2ad3e5a)).

## What review caught

- **my-vector:** a late restart could falsify a sealed record, and the month test never crossed a month.
  [Plan](plans/archive/2026-11-15-my-vector-prod-evidence.md),
  [build](https://github.com/KristjanHS/my-vector/commit/68822b0),
  [fix](https://github.com/KristjanHS/my-vector/commit/44bd1c3).
- **transcribe-offline:** when deleting a mismatched `uv.exe` failed, the check after it was skipped, so an
  unverified `uv.exe` ran.
  [Plan](https://github.com/KristjanHS/transcribe-offline/blob/main/docs/plans/archive/2026-09-27-security-critique-todo.md),
  [build](https://github.com/KristjanHS/transcribe-offline/commit/3d08dd8),
  [fix](https://github.com/KristjanHS/transcribe-offline/commit/1deb918).

## Guardrails

| Risk | What stops it |
|---|---|
| `rm -rf` on root or home, downloads piped to a shell | [Hook](../.claude/hooks/destructive-bash-gate.py), no bypass |
| Outside code fetched into a trusted folder | [Hook](../.claude/hooks/fetch-quarantine-gate.py), no bypass, once you list your trusted folders |
| Vendored code run outside its reviewed entry point | [Hook](../.claude/hooks/upstream-exec-gate.py), no bypass |
| Docker, browser or network tests in the default suite | [Hook](../.claude/hooks/external-process-test-gate.py), can be overridden |
| Lint findings growing | [Hook](../.claude/hooks/ruff-check.sh) against a committed baseline |
| Secrets in a commit | [Git hooks](../hooks/pre-commit), then [CI](../.github/workflows/gitleaks.yml), where a local skip can't reach |
| The agent reading secret files | An [instruction](../.claude/CLAUDE.md) only |

The [catalog](catalog.md) lists every piece.

## What is measured

- [How often review catches something, and how often agent commits are reverted](measurements/outcomes.md).
- Claude Code's bundled `/code-review` found no more than a plain fresh subagent and used about 14× the tokens
  ([benchmark](../.claude/references/subagent-dispatch.md#code-review-dispatch--evidence)).

I don't measure delivery speed or defect rates.

## What to copy first

1. The [reviewer](../.claude/agents/code-reviewer.md). It's one file.
2. The [destructive-command hook](../.claude/hooks/destructive-bash-gate.py).
3. The [secret scan in CI](../.github/workflows/gitleaks.yml).

[ADOPT.md](../ADOPT.md) has the steps and a [team checklist](../ADOPT.md#7-rolling-it-out-to-a-team).

## Limits

- One person, personal projects, Claude Code only. I haven't run it with a team or compared before and after.
- The published deny list is empty, so you write your own.
- If a Python hook crashes, it lets the call through.
