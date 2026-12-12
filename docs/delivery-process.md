# A safe, repeatable way to deliver with coding agents

I wrote this page for an engineering manager or CTO whose team is starting to use AI coding tools.
It describes the loop I run on my own projects and links the file behind each step.

## The problem

Your team ships more code with an agent, and you don't trust that code any more than you did before.

Two outside sources say the same:

- The [DORA 2025 report](https://dora.dev/research/2025/dora-report/) finds that AI amplifies what a team
  already has. Good practice gets faster, and so does weak practice.
- In the [Stack Overflow 2025 developer survey](https://stackoverflow.co/company/press/archive/stack-overflow-2025-developer-survey/),
  46% of developers say they distrust the accuracy of AI output.

My own work matches. Agent output can look done when it isn't. Code passes the tests the agent wrote
for itself, and a check reports green because it can't fail ([system.md](system.md)). So I don't
take the agent's word for it. In the loop I run, each step is checked by something its author
didn't write.

## The loop

```
  plan ──► execute ──► independent review ──► gates ──► commit
    ▲                                                     │
    └──────────── what the session learned ◄──────────────┘
```

1. **Plan.** Work starts from a written plan in `docs/plans/`, cut into stages that each end in a
   commit. [`mybrain`](../.claude/skills/mybrain/SKILL.md) turns a rough idea into a design by
   questioning it. When there's no executable plan, the executor writes one and stops instead of
   building ([`impag`, step 1](../.claude/skills/impag/SKILL.md)).
2. **Execute.** [`impag`](../.claude/skills/impag/SKILL.md) runs the plan a stage at a time. Each
   delegated piece is one committable slice. The subagent verifies its own work but doesn't commit.
   The orchestrator checks the changed files against the expected scope and then commits.
   [`qimpag`](../.claude/skills/qimpag/SKILL.md) is the same run with one round of questions first.
3. **Independent review.** At the stage boundary the full suite runs, then the stage's commits go to
   a fresh [`code-reviewer`](../.claude/agents/code-reviewer.md) subagent. It gets the plan and the
   commit range but none of the author's reasoning. It has to see evidence that each new check can
   fail, and when a doc or commit message states a number or a behaviour, it treats that as a claim
   to verify. Critical and Important findings are fixed and re-verified before the stage counts as
   done.
4. **Gates.** Hooks run on every tool call, whatever the agent intended. Git hooks and CI run again
   at commit, push and on the server. The list is in [guardrails.md](guardrails.md).
5. **Commit.** A rejected pre-commit hook counts as a red gate, and the rule is to fix the cause and
   never skip the hook ([`impag`, step 4](../.claude/skills/impag/SKILL.md)). After each commit the
   [budget hook](../.claude/hooks/impag-budget-check.py) reads the context size and tells a long run
   to wrap up at a clean boundary.

What a session learns goes back into the rules through [`retro`](../.claude/skills/retro/SKILL.md)
and [`reflect`](../.claude/skills/reflect/SKILL.md).

All five steps lean on the same rule, which is that a check must be able to fail. A new check ships
with a red demo: the line it guards is broken on purpose, and the check has to fail before it counts ([system.md](system.md),
[`rules/testing.md`](../.claude/rules/testing.md)).

## The guardrail layers

[guardrails.md](guardrails.md) has the full table.

| Layer | What it is here | Where |
|---|---|---|
| Permissions and deny rules | The published `settings.json` ships an empty `deny` list. My own deny rules stay in my private config. A checklist covers what to sweep before shipping one | [`settings.json`](../.claude/settings.json), [`pre-ship-sweeps.md`](../.claude/references/pre-ship-sweeps.md) |
| Secret-read guard | An always-loaded instruction: never open `.env*`, key or credential files unless asked. It is an instruction, not a hook | [`.claude/CLAUDE.md`](../.claude/CLAUDE.md) |
| Hooks | Scripts that block or flag a tool call: destructive shell commands, foreign code fetched into a trusted tree, vendored code run outside its sandbox, slow tests in the default suite, lint growth | [hooks README](../.claude/hooks/README.md) |
| Git hooks and CI | Credential and identity scans at commit and push. CI repeats the secret scan on the server, where a local skip cannot reach | [`hooks/pre-commit`](../hooks/pre-commit), [`hooks/pre-push`](../hooks/pre-push), [`gitleaks.yml`](../.github/workflows/gitleaks.yml), [`tests.yml`](../.github/workflows/tests.yml) |
| Review | A fresh reviewer agent per finished stage, with its model pinned | [`code-reviewer.md`](../.claude/agents/code-reviewer.md), [`agent-model-pin-gate.py`](../.claude/hooks/agent-model-pin-gate.py) |

Two of these are weaker than they sound. The secret-read guard only works if the model follows an
instruction. And this repo publishes no deny rules, so you have to write that layer yourself.

## What is measured

- [docs/measurements/README.md](measurements/README.md) collects the measurements.
- The README's [What's measured](../README.md#whats-measured) table gives the context cost of this
  config. It's generated from the repo, and `make test` fails when it goes stale
  ([`scripts/context_cost.py`](../scripts/context_cost.py)).
- The README's [Costs and limits](../README.md#costs-and-limits) section gives the per-call hook
  overhead, timed by [`scripts/time-hooks.sh`](../scripts/time-hooks.sh).
- The reviewer setup comes from a benchmark. The bundled `/code-review` found no more than a plain
  fresh subagent and used about 14× the tokens
  ([evidence](../.claude/references/subagent-dispatch.md#code-review-dispatch--evidence)).
- [system.md](system.md#review-loop-catch-what-slips-past-the-gates) links two public trails where
  review corrected a build: plan, build commit, fix commit.

I don't measure delivery speed or defect rates, and nothing here claims either.

## What a team would copy first

[ADOPT.md](../ADOPT.md) gives the order and a smoke test per step, and its
[§7](../ADOPT.md#7-rolling-it-out-to-a-team) has a first-week checklist. For a team I'd start with three:

1. The fresh-context reviewer, [`code-reviewer.md`](../.claude/agents/code-reviewer.md). It's one
   file, and it changes who checks the work.
2. The blocking hooks, starting with
   [`destructive-bash-gate.py`](../.claude/hooks/destructive-bash-gate.py)
   ([ADOPT.md §3](../ADOPT.md#3-runtime-hooks)).
3. The secret scan in CI, [`gitleaks.yml`](../.github/workflows/gitleaks.yml). A developer's
   machine can't skip this layer.

The loop [installs as a plugin](../README.md#install-the-loop-as-a-plugin). For the rest, you copy files
and merge `settings.json` by hand.

## Limits

- This is one person's setup on personal projects. I haven't run it with a team, and it isn't a
  team-scale study.
- I have no before-and-after comparison. A passing smoke test proves a piece is wired and fires. It
  doesn't prove the work got better ([ADOPT.md](../ADOPT.md)).
- The hooks assume Claude Code. The loop doesn't, but Claude Code is the only place I've run it.
- Hooks cost time on every call and can block valid work. The bloat check can trip on dense writing
  that's fine ([README](../README.md#costs-and-limits)).
- Python hooks exit 0 on an internal error, so a broken hook lets the call through. The destructive
  gate is the exception ([hooks README](../.claude/hooks/README.md)).
- A fresh reviewer still misses things. Review found gaps in this repo's own checks after they
  shipped ([README](../README.md#how-it-was-built)).
