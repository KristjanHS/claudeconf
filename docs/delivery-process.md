# A safe, repeatable way to deliver with coding agents

Agent output can look done when it isn't. Code passes the tests the agent wrote for itself, or a check
reports green because it can't fail: a leak scanner of mine printed "no leakage" and reported success when git
itself had failed ([fix](https://github.com/KristjanHS/claudeconf/commit/2ad3e5a)). So a fresh agent reviews the
finished work, and a new check counts only after it has been seen to fail. I run this alone, on personal
projects, with Claude Code.

**▶ Talk:** [If I don't read the code my agents write, what makes it trustworthy?](https://kristjanhs.github.io/talks/agentic-delivery-meetup/) (22 slides)

## The loop

```
  plan ──► execute ──► independent review ──► gates ──► commit
    ▲                                                     │
    └──────────── what the session learned ◄──────────────┘
```

1. **Plan.** Work starts from a written plan, cut into stages that each end in a commit.
2. **Execute.** An agent builds [one stage at a time](../.claude/skills/impag/SKILL.md) and commits as it goes,
   after checking the changed files against the plan's scope.
3. **Review.** The full test suite runs. Then a [fresh reviewer](../.claude/agents/code-reviewer.md) gets the
   plan, the commits and a few risky spots to check, but not the session that wrote the code. Some plans get one
   review at the end, not one per stage.
4. **Gates.** Claude Code hooks check the agent as it works, git hooks check each commit and push, and CI
   checks again after the push.
5. **Commit.** The stage is done when every finding the reviewer marked Critical or Important is fixed and
   committed.

## What review caught

- **[my-vector](https://github.com/KristjanHS/my-vector)**, a server for the Vector robot. A script puts a
  permanent git tag on the first seven days of real use without an unplanned restart. It could count a day too
  early, so a restart logged after midnight would have made the tag false.
  [Plan](plans/archive/2026-11-15-my-vector-prod-evidence.md),
  [build](https://github.com/KristjanHS/my-vector/commit/68822b0),
  [fix](https://github.com/KristjanHS/my-vector/commit/44bd1c3).
- **[transcribe-offline](https://github.com/KristjanHS/transcribe-offline)**, offline speech-to-text. Its
  installer runs `uv.exe`, which installs everything else. If deleting a copy with the wrong checksum failed, the
  next check was skipped and that copy ran.
  [Plan](https://github.com/KristjanHS/transcribe-offline/blob/main/docs/plans/archive/2026-09-27-security-critique-todo.md),
  [build](https://github.com/KristjanHS/transcribe-offline/commit/3d08dd8),
  [fix](https://github.com/KristjanHS/transcribe-offline/commit/1deb918).

## Guardrails

"No bypass" means the agent has no override, but a Python hook that crashes still lets the call through. Keep the
first three hooks in one folder, or the second and third silently allow everything.

| Risk | What guards against it |
|---|---|
| `rm -rf` on root or home, downloads piped to a shell | [Hook](../.claude/hooks/destructive-bash-gate.py), no bypass |
| Outside code fetched into a trusted folder | [Hook](../.claude/hooks/fetch-quarantine-gate.py), no bypass, once you list those folders |
| Third-party code in the repo run outside its reviewed entry point | [Hook](../.claude/hooks/upstream-exec-gate.py), no bypass |
| Docker, browser or network tests in the default suite | [Hook](../.claude/hooks/external-process-test-gate.py), can be overridden |
| Lint findings growing | [Hook](../.claude/hooks/ruff-check.sh) against a committed baseline |
| Secrets in a commit | [Git hooks](../hooks/pre-commit), if gitleaks is installed. [CI](../.github/workflows/gitleaks.yml) scans where a local skip can't reach, but only after the push |
| The agent reading secret files | A [starter deny list](secret-files-deny.json): copy its entries into `permissions.deny` in `~/.claude/settings.json`. It stops Claude's file tools and shell reads Claude Code recognizes, such as `cat`, but not a script that opens the file itself |
| A run that goes on too long | [Hook](../.claude/hooks/impag-budget-check.py) says to wrap up past 200k tokens of context |

The [catalog](catalog.md) lists every piece.

## What is measured

- [How often review catches something and agent commits are reverted](measurements/outcomes.md).
- On one change with two planted bugs, Claude Code's bundled `/code-review` found no more than a plain fresh
  subagent and used about 14× the tokens ([note](../.claude/references/subagent-dispatch.md#code-review-dispatch--evidence)).

## What to copy first

1. The [reviewer](../.claude/agents/code-reviewer.md), one file.
2. The [destructive-command hook](../.claude/hooks/destructive-bash-gate.py).
3. The [secret scan in CI](../.github/workflows/gitleaks.yml).

[ADOPT.md](../ADOPT.md) has the steps and a [team checklist](../ADOPT.md#7-rolling-it-out-to-a-team).

## Limits

I haven't run this with a team or compared before and after. I don't measure delivery speed or defect rates.
