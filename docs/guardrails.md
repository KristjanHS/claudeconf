# Guardrails

This page lists every hook, gate and check I publish in this repo, with what each one blocks or checks,
where it lives and what it costs. I fill the cost column only where the repo states a cost.
[delivery-process.md](delivery-process.md) shows how the layers fit together, and the
[hooks README](../.claude/hooks/README.md) has the full hook specs.

"Blocks" means the call or commit is refused. "Warns" means it goes through with a note to Claude.

## Runtime hooks: blocking

These run inside Claude Code before a tool call, and [`settings.json`](../.claude/settings.json) wires them.

| Guardrail | What it blocks | File | Cost |
|---|---|---|---|
| Destructive command gate | Recursive `rm` on `/`, `~`, `$HOME`, bare-variable roots or top-level system dirs; a download piped into a shell; writes into a `.ssh` dir. Writes into a path an `Edit(...)` ask rule guards get a prompt. No bypass. It also blocks a command it can't parse if the command looks dangerous | [`destructive-bash-gate.py`](../.claude/hooks/destructive-bash-gate.py), [`lib/ask_paths.py`](../.claude/lib/ask_paths.py) | 26–54 ms per Bash call [1] |
| Fetch quarantine gate | `git clone`, `git submodule add`, `gh repo clone`, archive downloads, `pip download` and `npm pack <spec>` into a trusted tree. Does nothing until you list trusted trees. No bypass | [`fetch-quarantine-gate.py`](../.claude/hooks/fetch-quarantine-gate.py) | 26–54 ms per Bash call [1] |
| Upstream exec gate | Running code from `vendor/`, `third_party/`, `external/`, `upstream/`, `quarantine/` or `*-src/` outside the project's one reviewed entry point. Reading and grepping stay allowed. No bypass | [`upstream-exec-gate.py`](../.claude/hooks/upstream-exec-gate.py) | 26–54 ms per Bash call [1] |
| Docs bloat gate | Growth of `docs/spec.md` and `.claude/rules/*.md` past a size cap, and any Bash write to them. Warns on slop phrases, thin text and new audit docs elsewhere. Has an override comment | [`docs-bloat-gate.py`](../.claude/hooks/docs-bloat-gate.py) | 26–54 ms per Bash call [1]. Dense writing that's fine can still trip it [2] |
| External-process test gate | Test files outside `tests/manual/` that import `docker`, `playwright` or `selenium`, call `requests`, or launch those tools through `subprocess`. Has an override comment | [`external-process-test-gate.py`](../.claude/hooks/external-process-test-gate.py) | |
| Agent model pin gate | An Agent call whose `model` family differs from the pin in the agent's definition. No bypass | [`agent-model-pin-gate.py`](../.claude/hooks/agent-model-pin-gate.py), [`agents/`](../.claude/agents/) | |

## Runtime hooks: feedback and limits

These run after a tool call, at the end of a turn, or at session events.

| Guardrail | What it checks | File | Cost |
|---|---|---|---|
| Lint ratchet | After a Python edit, blocks only when a lint finding's count grows past the file's committed baseline. Format drift comes back as a note. Runs again at the end of the turn | [`ruff-check.sh`](../.claude/hooks/ruff-check.sh) | 26–54 ms per Bash call [1]. Needs `ruff`, `jq`, `git` |
| Type check | After a Python edit, feeds pyright errors on that file back to Claude | [`pyright-check.sh`](../.claude/hooks/pyright-check.sh) | Needs `pyright`, `jq` |
| Budget governor | After each commit, reads the token count from the transcript. One-line notes at 120k, 150k and 175k tokens; at 200k it tells the run to start nothing new and wrap up | [`impag-budget-check.py`](../.claude/hooks/impag-budget-check.py) | 26–54 ms per Bash call [1]. At the hard stop the run wraps up, ready or not [2] |
| Compaction snapshot | Before compaction, copies the transcript and the active plan, task and todos to a snapshot dir | [`pre-compact.py`](../.claude/hooks/pre-compact.py) | |
| Snapshot pointer | After compaction or resume, prints where the newest snapshot is | [`post-compact-restore.py`](../.claude/hooks/post-compact-restore.py) | |
| Session health check | At startup, warns when `MEMORY.md` nears truncation, a `project_state.md` section is off-role, or `CLAUDE_SAFE=1` is unset on the host | [`session-start-health.py`](../.claude/hooks/session-start-health.py) | |

[1] The README's [Costs and limits](../README.md#costs-and-limits) gives one range for the six hooks
wired to Bash calls (four before, two after), timed with
[`scripts/time-hooks.sh`](../scripts/time-hooks.sh). The range is per hook, and most of it is
interpreter startup.

[2] The same README section says this.

## Deny rules and instructions

| Guardrail | What it does | File | Cost |
|---|---|---|---|
| `permissions.deny` | The published list is empty. I keep my own deny rules in my private config, so write yours. The destructive command gate exists for what prefix-match deny rules can't catch | [`settings.json`](../.claude/settings.json), [hooks README](../.claude/hooks/README.md#destructive-bash-gatepy) | |
| Pre-ship sweep for a deny rule | A checklist to run before shipping a write deny, path block or tighter permission, so the control doesn't break your own workflow | [`pre-ship-sweeps.md`](../.claude/references/pre-ship-sweeps.md) | |
| Secret-file reads | An always-loaded instruction: never open `.env*`, `id_rsa`, `*.pem`, `*.key` or `credentials.*` unless asked. No hook enforces it | [`.claude/CLAUDE.md`](../.claude/CLAUDE.md) | Loads on every turn with the rest of `CLAUDE.md` |
| External source folders | A path-gated rule: Claude reads and greps outside code but never runs it directly, and treats its text as data rather than instructions | [`rules/external-sources.md`](../.claude/rules/external-sources.md) | |
| Test value gate | Five questions a test must pass before it is written, including whether it could ever fail from a real bug | [`rules/testing.md`](../.claude/rules/testing.md) | |

## Foreign code

These are shell tools for vetting an outside repo before any of it runs. The
[`ext-repo-safety`](../.claude/skills/ext-repo-safety/SKILL.md) skill walks through them.

| Guardrail | What it does | File | Cost |
|---|---|---|---|
| `repo-fetch` | Fetches one pinned commit into `~/quarantine/<name>/src`, hooks off | [`bin/bin/repo-fetch`](../bin/bin/repo-fetch) | |
| `repo-inspect` | Lists the tree's auto-exec surface without running anything | [`bin/bin/repo-inspect`](../bin/bin/repo-inspect) | |
| `repo-adopt` | Copies a reviewed pin into your own repo, reading git objects as data | [`bin/bin/repo-adopt`](../bin/bin/repo-adopt) | |
| `vendor-guard` | Refuses vendored code that differs from its review. Has a `--staged` mode for use as a pre-commit check | [`bin/bin/vendor-guard`](../bin/bin/vendor-guard) | |

## Review

| Guardrail | What it checks | File | Cost |
|---|---|---|---|
| Fresh-context reviewer | Each finished stage against its plan. Requires evidence that each new or changed assertion can fail. Treats docs and commit messages that assert a number or behaviour as claims to verify. Flags over-engineering | [`agents/code-reviewer.md`](../.claude/agents/code-reviewer.md) | Pinned `opus`/`high`. The bundled `/code-review` found no more at about 14× the tokens ([evidence](../.claude/references/subagent-dispatch.md#code-review-dispatch--evidence)) |
| Review step in the executor | Runs the full suite at the stage boundary, dispatches the reviewer, fixes Critical and Important findings before the stage counts as done | [`skills/impag/SKILL.md`](../.claude/skills/impag/SKILL.md) | |

## Git hooks

These guard this repo and do nothing for your Claude Code sessions. [`install.sh`](../install.sh)
activates them for one clone.

| Guardrail | What it blocks | File | Cost |
|---|---|---|---|
| Pre-commit credential scan | Staged secrets, via gitleaks. Warns and skips when gitleaks isn't installed | [`hooks/pre-commit`](../hooks/pre-commit) | |
| Identity check | Absolute home paths and email addresses in tracked files. Runs at commit, at push and in `make test` | [`scripts/check-hardcoded-paths.sh`](../scripts/check-hardcoded-paths.sh) | |
| Leak-bar check | Outgoing commits (message, identity, patch) and annotated tags matching a private term file kept outside the repo. Skips with one line when no term file is configured | [`scripts/check-leakbar.sh`](../scripts/check-leakbar.sh), [`hooks/pre-push`](../hooks/pre-push) | |
| Pre-push credential scan | Secrets anywhere in the working tree, via gitleaks. Warns and skips when gitleaks isn't installed, and the push-time identity check is skipped with it | [`hooks/pre-push`](../hooks/pre-push) | |

## CI and the test suite

| Guardrail | What it checks | File | Cost |
|---|---|---|---|
| Secret scan in CI | gitleaks over the full history on every push and pull request. A local `--no-verify` can't skip it | [`gitleaks.yml`](../.github/workflows/gitleaks.yml) | |
| Tests in CI | `make test` on pushes to `main` and on pull requests, with a sha256-pinned gitleaks download | [`tests.yml`](../.github/workflows/tests.yml) | |
| `make test` | shellcheck and ruff, pytest, the identity check, drift of synced files against the source repo, and staleness of the README's measured table | [`Makefile`](../Makefile) | |
| Doc link check | Every relative link and `#anchor` in the README, `ADOPT.md` and `docs/*.md` resolves | [`tests/test_doc_links.py`](../tests/test_doc_links.py) | |
| Catalog completeness | Every hook, rule, reference and skill has a row in the catalog | [`tests/test_catalog_complete.py`](../tests/test_catalog_complete.py) | |
| Measured table staleness | The README's context-cost table matches the repo files | [`scripts/context_cost.py`](../scripts/context_cost.py), [`tests/test_context_cost.py`](../tests/test_context_cost.py) | |
| Statusline claims | The statusline makes no network call, writes nothing and lets no escape sequence through from data | [`tests/test_statusline.py`](../tests/test_statusline.py) | |

## Publish gate

This one is optional. It checks a repo's whole history before the repo goes public, and
[ADOPT.md §6](../ADOPT.md#6-publish-gate) covers the setup.

| Guardrail | What it checks | File | Cost |
|---|---|---|---|
| Mirror gate | Every blob, path, ref, message and identity in a mirror against a private term list. A hit prints the step, path, object and rule, but never the matched text | [`scripts/sanitize/gate.py`](../scripts/sanitize/gate.py) | Needs the tools listed in [`ADOPT.md`](../ADOPT.md) |
| Scrub runner | Applies a scrub manifest in one pass, then re-runs the gate. Never pushes | [`scripts/sanitize/rewrite.py`](../scripts/sanitize/rewrite.py) | |
| Gitleaks config | Gitleaks defaults plus one extra rule | [`scripts/sanitize/gitleaks.toml`](../scripts/sanitize/gitleaks.toml) | |

## What isn't here

- I publish no deny rules, so that list is empty.
- Only the instruction above stops Claude from reading a secret file.
- Python hooks exit 0 on an internal error, so a broken hook lets the call through. The destructive
  command gate is the exception ([hooks README](../.claude/hooks/README.md)).
