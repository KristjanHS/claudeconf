# A safe, repeatable way to deliver with coding agents

Agent output can look done when it isn't. Code passes the tests the agent wrote for itself, or an automated
check reports success because it was written in a way that can never report failure. So a fresh agent reviews
the finished work, and I trust a new check only after I've seen it catch a real failure. I run this alone, on
personal projects, with Claude Code.

## The setup is public: claudeconf

The setup on this page lives in one repo, **[claudeconf](https://github.com/KristjanHS/claudeconf)**: the
reviewer agent, the hooks, the rules and the plan-and-review loop, in pieces you can copy. The loop
[installs as a Claude Code plugin](../README.md#install-the-loop-as-a-plugin); the rest you copy by hand. If you only take one thing, start with [What to copy first](#what-to-copy-first).

## The loop

```
  plan ──► execute ──► independent review ──► gates ──► commit
    ▲                                                     │
    └──────────── what the session learned ◄──────────────┘
```

1. **Plan.** Work starts from a written plan, cut into stages that each end in a commit.
2. **Execute.** An agent builds [one stage at a time](../.claude/skills/impag/SKILL.md) and commits as it goes,
   after checking that it only changed the files the plan named.
3. **Review.** The full test suite runs. Then a [fresh reviewer](../.claude/agents/code-reviewer.md) gets the
   plan, the commits and a few risky spots to check, but not the conversation of the agent that wrote the code,
   so it doesn't inherit that agent's assumptions. Some plans get one review at the end, not one per stage.
4. **Gates.** Small scripts (Claude Code hooks) check each action the agent takes, git hooks check each commit
   and push, and CI checks again after the push.
5. **Commit.** The stage is done when every finding the reviewer marked Critical or Important is fixed and
   committed.

## Examples of what review caught in my projects

- **[my-vector](https://github.com/KristjanHS/my-vector)**, a server for the Vector robot. A script marks a
  release as proven, with a permanent git tag, once it has run seven days without an unplanned restart. Review
  found it could count a day too early: a restart logged after midnight on the last day would have gone
  unnoticed, and the tag would claim seven clean days that weren't.
  [Plan](plans/archive/2026-11-15-my-vector-prod-evidence.md),
  [build](https://github.com/KristjanHS/my-vector/commit/68822b0),
  [fix](https://github.com/KristjanHS/my-vector/commit/44bd1c3).
- **[transcribe-offline](https://github.com/KristjanHS/transcribe-offline)**, offline speech-to-text. Its
  installer runs `uv.exe`, which then installs everything else, and checks the file's checksum first. Review
  found that if a copy with the wrong checksum couldn't be deleted, the installer skipped the next check and ran
  that copy anyway.
  [Plan](https://github.com/KristjanHS/transcribe-offline/blob/main/docs/plans/archive/2026-09-27-security-critique-todo.md),
  [build](https://github.com/KristjanHS/transcribe-offline/commit/3d08dd8),
  [fix](https://github.com/KristjanHS/transcribe-offline/commit/1deb918).

## Guardrails

"No bypass" means the agent can't turn the hook off. One catch: if a hook script crashes, the action goes through
anyway. The second and third hooks load code from the first, so keep all three in one folder; split up, they
crash and let everything through.

| Risk | What guards against it |
|---|---|
| `rm -rf` on root or home, downloads piped to a shell | [Hook](../.claude/hooks/destructive-bash-gate.py), no bypass |
| Outside code fetched into a trusted folder | [Hook](../.claude/hooks/fetch-quarantine-gate.py), no bypass, once you list those folders |
| Outside code kept in the repo being run anywhere but its sandbox | [Hook](../.claude/hooks/upstream-exec-gate.py), no bypass |
| Docker, browser or network tests in the default suite | [Hook](../.claude/hooks/external-process-test-gate.py), can be overridden |
| New lint warnings | [Hook](../.claude/hooks/ruff-check.sh) stops the agent when lint warnings grow past the saved baseline |
| Secrets in a commit | [Git hooks](../hooks/pre-commit), if gitleaks is installed. [CI](../.github/workflows/gitleaks.yml) scans where a local skip can't reach, but only after the push |
| The agent reading secret files | A [starter deny list](secret-files-deny.json): copy its entries into `permissions.deny` in `~/.claude/settings.json`. It stops Claude's file tools and shell reads Claude Code recognizes, such as `cat`, but not a script that opens the file itself |
| A run that goes on too long | [Hook](../.claude/hooks/impag-budget-check.py) says to wrap up past 200k tokens of context |

The [catalog](catalog.md) lists every piece.

## What is measured

- [How often review catches something and agent commits are reverted](measurements/outcomes.md).
- On one change with two planted bugs, Claude Code's bundled `/code-review` found no more than a plain fresh
  subagent and used about 14× the tokens ([note](../.claude/references/subagent-dispatch.md#code-review-dispatch--evidence)),
  so I use my own single [reviewer](../.claude/agents/code-reviewer.md) instead.

## What to copy first

1. The [reviewer](../.claude/agents/code-reviewer.md), one file.
2. The [destructive-command hook](../.claude/hooks/destructive-bash-gate.py).
3. The [secret scan in CI](../.github/workflows/gitleaks.yml).

[ADOPT.md](../ADOPT.md) has the steps and a [team checklist](../ADOPT.md#7-rolling-it-out-to-a-team).

## Limits

I haven't run this with a team or compared before and after. I don't measure delivery speed or defect rates.

## Talk

I gave this as a university guest lecture:
[If I don't read the code my agents write, what makes it trustworthy?](https://kristjanhs.github.io/talks/agentic-delivery-meetup/)
(22 slides).
