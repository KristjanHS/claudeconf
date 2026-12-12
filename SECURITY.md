# Security policy

## What this repo is

claudeconf is configuration for Claude Code: rules, skills, agents, hooks and the scripts that
support them. The `delivery-loop` plugin installs five skills, an agent and a hook that runs `python3`
after each tool call; everything else you copy into your own setup. See [README.md](README.md) for what
each piece does.

## Supported version

Only the latest `main` is supported. Fixes land there; there are no maintained release branches.

## Reporting a vulnerability

Please report privately through GitHub: open the repo's **Security** tab and choose
**Report a vulnerability**. Do not open a public issue for a security problem.

Include what you found, where (file and line), and how to reproduce it. I will reply in the
advisory thread and credit you in the fix unless you ask me not to.

## In scope

- Hooks and scripts that run on your machine (`.claude/hooks/`, `hooks/`, `bin/`, `scripts/`,
  `install.sh`): command injection, unsafe file handling, a guard that can be bypassed.
- Secrets or private data committed to the repo.
- Guidance in rules, skills or docs that would lead you to weaken your own security if followed.
- The repo's CI workflows (`.github/workflows/`).

## Out of scope

- Bugs in Claude Code itself, or in third-party tools the config calls. Report those upstream.
- Problems that only appear after you have modified the copied files.
