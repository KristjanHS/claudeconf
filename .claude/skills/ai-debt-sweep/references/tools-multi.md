# Tools — language-agnostic

`$T` = `~/.cache/ai-debt-sweep/tools-<lockhash>/node_modules/.bin` (pinned cache built from the bundled `tools/package.json`, list in `tools-typescript.md`).
PATH binaries: scc, gitleaks, osv-scanner. Python via `uvx tool==ver`. Missing tool → skipped-adapter row, never a silent 0.

`B*` / `C-B*` = study tags (legend: [catalog.md](catalog.md)); shipped probes live in `<skill>/scripts/` and `<skill>/tools/`, "not shipped" rows have none.
`C verdict` = measured on crash-dash (the `C-B*` runs); precision = sampled TP/n. Commands run from the target repo root.

## ast-grep

| Item | Value |
|---|---|
| pin | `@ast-grep/cli@0.51.1`, always `$T/ast-grep` |
| never | bare `sg`: on PATH it may be shadow-utils `newgrp` (B3, B7) |
| lines | 0-based in JSON → +1 before keying (B6) |
| output | `--json=stream` or `--json=compact` |

## Detectors

| Tool@pin | Install | Census invocation | Exemptions / filters | C verdict | Class |
|---|---|---|---|---|---|
| scc@4.1.0 | PATH (`go install github.com/boyter/scc/v4@v4.1.0`) | `scc --by-file -f json .` | saturation = `Comment/(Code+Comment)` per file, ranked vs repo p90, never absolute; non-test files ≥40 lines | not smoked (absent); replaces the ast-grep `kind: comment` stand-in (2/2 at p90, C-B6) | comment-saturation, long-function-file (file LOC, shell incl.) |
| jscpd@5.4.2 | `$T/jscpd` | `jscpd . --format typescript,javascript,css --min-tokens 50 --ignore-identifiers --similarity=0.8 --kind exact,renamed,similar,gap --ignore <IGN> -r json -o <out>` | one root `.` (multi-root drops the root prefix); `--format` mandatory (data files = ~70% of hits); `<IGN>` = tests, archive, `node_modules`, `docs`, `data`, `.claude`, `*.config.*`; census post-filter: same-file pairs ≤3 lines apart, import/export-only fragments | KEEP 80% (raw 60%; @30 tokens 13–40%) (C-B2) | copy-paste-clones |
| jscpd guard | `$T/jscpd` | same + `--baseline-from-ref HEAD --fail-on-new-clones 0` | read-only on the worktree | KEEP: rc=1 on a seeded copy, rc=0 clean (C-B2) | copy-paste-clones (guard) |
| jscpd `--semantic` | `$T/jscpd` | `XDG_CACHE_HOME=~/.cache/ai-debt-sweep/jscpd jscpd <changed files> --semantic --semantic-scope same --semantic-same-threshold 0.85 --kind semantic -r json -o <out>` (after `--semantic-download jina-embeddings-v2-base-code`) | changed scope or per dir only (repo-wide >600 s); 324 MB model cache; mutual-nearest-neighbour only | KEEP ~90% @≥0.85; 20% @0.45 (C-B2) | repo-helper-reimplementation |
| comment probes `hist` / `convo` / `satd-agent` / `narrate` / `satd-weak` | `$T/ast-grep` | `ast-grep scan -c <skill>/tools/comment-sgconfig.yml --json=stream <roots>` (ships `hist` + `convo` only; `satd-agent` not shipped = census not-built row) | `hist`: per-site + LLM judge + `--since` ratchet, never a block (ruling provenance is kept on purpose); `convo`: pre-commit block; `narrate`, `satd-weak`: density metric | `hist` KEEP 16/16; `convo`/`satd-agent` N/A-0, fixture fires 3 (C-B6) | comment-saturation, agent-satd |
| `cite_probe.py` git-deleted tier (not shipped; ported into census) | stdlib + git | census `cite` adapter (archive dirs excluded) → keep cites matching a path in `git log --diff-filter=DR --name-status` | drop lines saying deleted/formerly/retired/ex-/was/removed; exclude vendored skills + dated research docs | TRIAL 40% → 75% with the negation filter (post-hoc) (C-B6) | doc-drift |
| gitleaks@8.30.1 | PATH | `gitleaks dir . -c <census.toml> --report-format json --report-path - --no-banner --redact=100` | census toml = `[extend] path = "<repo>/.gitleaks.toml"` + Supabase rules with a non-capturing JWT group (`<skill>/tools/gitleaks-census.toml`); allowlist `node_modules/ .git/ .stryker-tmp/`; gitignored `.env*`/`.vercel/` unranked; `dist/` only if it exists | KEEP extending the repo config (45 → 10 hits; 0 TP, all gitignored env) (C-B7) | hardcoded-secret → security-review hand-off |
| agnix@0.61.0 | `$T/agnix` (`--ignore-scripts` skips its binary: census runs `node install.js` once in the cache, checksum-verified) | `agnix --format json .` | rot = `REF-*`, `CC-MEM-001/004/011`, `XP-*`; `AS-*`/`CC-SK-*` → skill-quality bucket; exclude vendored skills; disable `CC-MEM-012` on `.claude/rules` `name`/`description`; `XP-SK-*` → skill-quality; drop `REF-001` on `@<version>` pins | KEEP rot rules only; 0 in scope, fixture fires 4 (C-B6) | instruction-file-rot |
| `instr_probe.py` | stdlib + git | not shipped (census not-built row) | `git ls-files` → untracked fixtures read 0 | N/A-0, fixture 1/1 (C-B6) | instruction-file-rot |
| `dep_probe.py` | stdlib, network | not shipped (census not-built row); would read knip `unlisted` + deptry DEP001 | `UNKNOWN` (offline, exit 1) = re-run, never clean; `--extra` takes dist names, not import names | N/A-0, fixture NOT_FOUND + UNPINNED (C-B7) | hallucinated-dependency, unpinned-added-dep |
| `rls_static.py` | stdlib | not shipped (census not-built row) | Supabase migrations only | N/A-0 true, fixture fires both (C-B7) | supabase-rls-client-secrets → security-review hand-off |
| osv-scanner@2.5.1 | PATH | `osv-scanner scan source -r --format json .` | — | N/A-0, no must-fire run (C-B7) | vuln deps → security-review hand-off |
| `residue_probe.py` twin-file arm | stdlib + git | not shipped (census not-built row) | twin-file arm only (scratch/backup arms: see DROP) | N/A-0, fixture `used_v2.ts` fires (C-B3) | parallel-implementations |
| `knob_bump.py` | stdlib | not shipped; input `git diff -U0 <base>...HEAD` | exempt `*.test.*` | diff guard; raw 0/8 → 0 hits after exemption (C-B1) | brute-force-fix |
| `entrypoints_probe.py` | stdlib + git | not shipped | LLM-judge feed only | TRIAL 10–40% (C-B6) | workflow-complication |
| `doc_spam_probe.py` orphan tier | stdlib + git | not shipped; allow `docs/plans/**`, `**/archive/**` | LLM-judge feed only | TRIAL, 6/6 judge-worthy (C-B6) | agent-doc-spam |
| lizard@1.25.1 | `uvx --from lizard==1.25.1 lizard` | `lizard -Ecognitive --csv <paths>` (no header; parse with `csv.reader`) | stacks with no native cognitive tool only; `src: "lizard"` | TRIAL, not smoked (B4a) | cognitive-complexity (fallback) |

## Slice gates and weights

| Tool | Invocation | Rule | Verdict |
|---|---|---|---|
| `diff_residue.py` | not shipped; input `git diff -U0 -M <merge-base>...HEAD` + `findings.json` | feed KEEP rows only; `-M`, never `--no-renames`; merge-base, never per commit | filter correct; precision = its input's (C-B3) |
| `removed_guards.py` | `git diff -U0 <slice-base> -- <paths> \| python3 -I <skill>/scripts/removed_guards.py` | per-slice refactor gate only | KEEP as gate: 1/1 injected mutant, 0 flags on 3 clean refactors (C-B4c) |
| `hotspots.py` | not shipped; input `git log --numstat --no-renames --since=12.months` | relative paths; churn = tiebreak column only | no effect, ρ=0.998 vs cognitive-only (C-B4a) |

## Porting notes (fix before reuse)

| Item | Fix |
|---|---|
| gitleaks JWT group | non-capturing `(?:…)`; a capturing group makes `Secret` = group 1 (allowlists miss, `Match` unredacted); fixed copy: `<skill>/tools/gitleaks-census.toml` |
| gitleaks config | compose with `[extend]`, never replace the repo's `.gitleaks.toml` |
| `removed_guards.py` | normalise call atoms to callee + argument identifiers; read `.filter`/`.some`/arrow-body predicates; drop atoms with an unbalanced `{`/`}` |
| `cite_probe.py` parser (not shipped) | skip `npm run -<flag>`, bare `.ext`, scheme-less `host.tld/…`, `memory/` and `~` paths, slash-words with no extension and no tracked first segment, `git check-ignore` paths |
| `doc_spam_probe.py` (not shipped) | one `git log --name-status --format=%H` pass instead of per-file `git log --follow` |

## DROP

- DROP: `cite_probe.py` as-is — 7% (C-B6)
- DROP: `doc_spam_probe.py` spam tier without default `--allow` — 0/11 (C-B6)
- DROP: `residue_probe.py` scratch-name `bar|foo|test\d*` and `\(\d+\)` backup arms — 0/7 (C-B3)
- DROP: `removed_guards.py` as a history detector — 7% (C-B4c)
- DROP: churn as a rank weight — ρ=0.998 (C-B4a)
- DROP: ast-grep idiom census (`idiom.error.*`, `idiom.retry.*`) as a finding source — 0/15, 2/4 (C-B4d)
- DROP: gitleaks with a standalone config replacing the repo's — 45 hits, allowlists lost (C-B7)
- DROP: semgrep — not a C top pick (B1 REJECT, B5/B7 TRIAL); a security review owns it (C-B7)
