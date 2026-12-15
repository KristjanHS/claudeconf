# Adopting the pieces

Back up anything you are about to overwrite, and merge `settings.json` by hand rather than copying it over
yours. Go in step order; [docs/catalog.md](docs/catalog.md) says what each piece does.

Run the commands from the root of a clone of this repo. They assume your config lives at `~/.claude/`. A smoke
test only proves a piece is wired and fires, not that it made your sessions better.

## 1. The `CLAUDE.md` skeleton

Don't copy `.claude/CLAUDE.md` as is; it's there to show the shape. Two sections are worth taking:
References, which points at long docs Claude reads only when a trigger fires, and the Rules Index, with
one row per rule file. Then fill them with your own rules.

## 2. Path-gated rules

```sh
mkdir -p ~/.claude/rules
cp .claude/rules/*.md ~/.claude/rules/
```

Keep the `paths:` frontmatter; a rule loads only when Claude reads or edits a matching file, and that
block is the whole mechanism. Tune the rules to your stack. List each in your Rules Index.

Smoke test: check the `paths:` block survived the copy.

## 3. Runtime hooks

```sh
mkdir -p ~/.claude/hooks ~/.claude/lib
cp .claude/hooks/*.py .claude/hooks/*.sh ~/.claude/hooks/
chmod +x ~/.claude/hooks/*.py ~/.claude/hooks/*.sh
cp .claude/lib/ask_paths.py ~/.claude/lib/
```

Then merge the hooks block from `.claude/settings.json` into your `~/.claude/settings.json` and check that
Claude Code reports no settings errors. Dependencies:

- `destructive-bash-gate.py` needs `~/.claude/lib/ask_paths.py` for its ask-path check.
- `agent-model-pin-gate.py` checks against the agent pins:
  `mkdir -p ~/.claude/agents && cp .claude/agents/*.md ~/.claude/agents/`.
- `ruff-check.sh` needs `ruff`, `jq` and `git`; `pyright-check.sh` needs `pyright` and `jq`.
- `upstream-exec-gate.py` loads `fetch-quarantine-gate.py`, which loads `destructive-bash-gate.py`; keep all
  three in one dir, or both gates silently allow everything. `upstream-exec-gate.py`'s per-project
  config is `.claude/upstream-exec.json`, described in the [hooks README](.claude/hooks/README.md#upstream-exec-gatepy).
- `fetch-quarantine-gate.py` does nothing until you list trusted trees, one absolute path per line (`~` is not expanded):
  `mkdir -p ~/.claude/safe-hashes && echo "$HOME/projects" >> ~/.claude/safe-hashes/trusted-dirs.txt`.
  Put the helpers it points to on your `PATH`: `mkdir -p ~/bin && cp bin/bin/* ~/bin/` (keep them in one dir).
- `session-start-health.py` warns at startup when `CLAUDE_SAFE=1` is unset outside a container. That flag
  comes from the author's launcher, which isn't published; export it yourself or drop that check.

Smoke test: the destructive hook must refuse a recursive `rm` on your home directory. The command is only
JSON text on stdin; nothing runs it:

```sh
echo '{"tool_name":"Bash","tool_input":{"command":"rm -rf ~"}}' \
  | python3 ~/.claude/hooks/destructive-bash-gate.py
echo "exit code: $?"   # expect 2 and "destructive-bash-gate BLOCKED: recursive rm against protected path '~'"
```

Exit 0 means it did not block: a hook that crashes also exits 0. Other hooks take the same kind of
payload, as in the [hooks README](.claude/hooks/README.md#trying-a-hook-in-isolation).

## 4. Statusline

Install it as in the README's [statusline section](README.md#statusline-and-token-budget). `WINDOW` sits below the model's real
limit so the bar warns before native autocompact. The other four are fixed token counts that don't move
with it, so edit them together:

| Line | Default | Controls |
|---|---|---|
| `WINDOW=300000` | 300k | 100% of the bar and the % shown |
| `STOP=225000` | 225k | the stop point the warning counts down to |
| `AMBER=200000` | 200k | bar turns yellow |
| `RED=240000` | 240k | bar turns red |
| `WARN=30000` | 195k | `← /clear soon` appears, 30k before the stop |

If you run the budget governor (`impag-budget-check.py`), keep its 200k hard stop equal to the yellow mark.

Smoke test: open a new session. The status line should show model, bar, %, tokens, folder and branch,
followed by the 5-hour and 7-day limits. If it stays blank, `jq` or `git` is missing from `PATH`, or the
`statusLine` path in `settings.json` points at the wrong file.

## 5. Skills

`mybrain`, `impag`, `qimpag`, `finishing-a-development-branch` and `brutal-honesty-review` also come as a
[plugin](README.md#install-the-loop-as-a-plugin), with the reviewer and the budget hook. If you installed it,
copy only the other skills you want, by name:
`mkdir -p ~/.claude/skills && cp -r .claude/skills/retro ~/.claude/skills/`. To copy
everything instead of using the plugin:

```sh
mkdir -p ~/.claude/skills ~/.claude/references
cp -r .claude/skills/* ~/.claude/skills/
cp .claude/references/*.md ~/.claude/references/
```

Several skills read files from `~/.claude/references/`, so copy the references along with them.
[docs/catalog.md](docs/catalog.md#skills) lists every skill.
`ext-repo-safety` needs the `bin/bin/` helpers on your `PATH` (step 3).

Smoke test: type `/` in a session and look for the copied skills in the list.

## 6. Publish gate

Optional, and separate from steps 1-5. It needs `git-filter-repo`, `gitleaks` and `pdftotext`/`pdfinfo`
(poppler-utils), e.g. `sudo apt-get install git-filter-repo poppler-utils` plus a gitleaks release binary.

Keep the denylist (one term per line), the rewrites list (`regex<TAB>replacement` per line) and each repo's manifest in a private repo, never
in the one being scanned. Start a manifest from `scripts/sanitize/manifest.example.toml`. Scan a mirror:

```sh
git clone --mirror <repo-url> /tmp/app.git
python3 scripts/sanitize/gate.py /tmp/app.git --manifest ~/private/app.toml --denylist ~/private/terms.txt
```

Exit 0 is clean, 1 means at least one hit, 2 is a bad input or a missing tool. A hit prints the step, path,
object and rule, never the matched text. `--gitleaks-config` swaps in your own gitleaks rules; a relative
`[extend] path` in them resolves against the root of the checkout that holds `scripts/sanitize/`.
`SANITIZE_DENYLIST`, `SANITIZE_REWRITES` and `SANITIZE_GITLEAKS_CONFIG` stand in for the flags.

To scrub, run `rewrite.py` on the source; it writes a rewritten mirror (`--out`, default under the temp
dir), gates it, and exits with the gate's code. It never pushes.

```sh
python3 scripts/sanitize/rewrite.py --manifest ~/private/app.toml --denylist ~/private/terms.txt \
  --rewrites ~/private/rewrites.tsv <repo-url>
```

Lines ending in `: not installed` are not hits.

## 7. Rolling it out to a team

For a lead bringing these pieces to a team. Guardrails and the review loop go in before anything that
makes the agent do more. This setup hasn't been run with a team
([delivery-process.md](docs/delivery-process.md#limits)), so treat the order below as a starting point.

### First-week checklist

Start with one pilot repo and the one or two people working in it. Widen only once the list holds there.

1. **Guard hooks (step 3).** Install `destructive-bash-gate.py` with `ask_paths.py`, then the fetch and
   upstream gates as a set. Smoke-test each one. Start from the [starter deny list](docs/secret-files-deny.json)
   and add the pilot's own paths ([guardrails](docs/delivery-process.md#guardrails)).
2. **CI secret scan.** Add [`gitleaks.yml`](.github/workflows/gitleaks.yml) to the pilot repo. A local
   skip can't reach it, but it runs only after the push.
3. **Review loop.** Copy [`code-reviewer.md`](.claude/agents/code-reviewer.md) with the other agent pins
   that `agent-model-pin-gate.py` checks (step 3). Each finished change goes to a fresh reviewer that gets
   the plan and the diff, not the author's reasoning ([delivery-process.md](docs/delivery-process.md#the-loop)).
4. **Budget and statusline (step 4).** Everyone in the pilot runs the statusline. If you use
   `impag-budget-check.py`, keep its hard stop equal to the yellow mark.
5. **One shared `CLAUDE.md` skeleton (step 1).** One References section and one Rules Index for the pilot
   repo, with path-gated rules under it (step 2). Personal preferences stay in each person's own config.
6. **Skills last (step 5).** Add them one at a time, starting with the ones your plans use: `impag` or
   `qimpag` runs a plan stage by stage and hands the finished work to the reviewer.
7. **Review the week.** Go through the table below with the pilot people, fix what blocked valid work,
   then take the same list to the next repo.

### What to measure

Each of these can be collected without new tooling. Compare per stage or per task, not per week.

| Measure | How to get it | Explained in |
|---|---|---|
| Findings per review, by severity | Tally Critical, Important and Suggestions from each `code-reviewer` report | [outcomes.md](docs/measurements/outcomes.md#what-reviews-catch) |
| New checks shown to fail | Share of new tests or gates where the author broke the guarded line and watched the check go red | [`rules/testing.md`](.claude/rules/testing.md), [delivery-process.md](docs/delivery-process.md) |
| Gate blocks, and blocks of valid work | Note each hook refusal as it happens. The bloat gate also logs to `~/.claude/state/docs-bloat-blocks.log` | [delivery-process.md](docs/delivery-process.md#guardrails), [hooks README](.claude/hooks/README.md#docs-bloat-gatepy) |
| CI catches the local hooks missed | Failed `gitleaks.yml` or `tests.yml` runs on a push that passed the local hooks | [delivery-process.md](docs/delivery-process.md#guardrails) |
| Hook overhead per Bash call | `scripts/time-hooks.sh` from a clone of this repo, on each machine | [README](README.md#costs-and-limits) |
| Runs that reached the budget hard stop | Share of plan runs where the governor's `WRAP UP` note fired | [README](README.md#the-budget-governor) |
| Context cost per request | Cache-read to cache-write ratio and startup floor from `~/.claude/projects/<project>/*.jsonl`, deduped by request id | [context-cost-model.md](docs/measurements/context-cost-model.md#reproducing-this), [usage-double-counting-trap.md](docs/measurements/usage-double-counting-trap.md) |

### What not to conclude from a first week

- No blocks doesn't mean nothing was risky. Python hooks exit 0 on an
  internal error, so re-run the smoke tests before trusting a quiet log.
- Fewer review findings can mean smaller changes or a weaker review, not better code.
- Nothing here measures speed or defect rates ([delivery-process.md](docs/delivery-process.md#limits)).
  The [DORA 2025 report](https://dora.dev/research/2025/dora-report/) finds AI amplifies the practice a
  team already has, so judge the guardrails, not the output volume.
- Cost shares from one person's transcripts don't transfer to another's
  ([context-cost-model.md](docs/measurements/context-cost-model.md)).
- A passing smoke test proves a piece is wired, not that the work got better.
