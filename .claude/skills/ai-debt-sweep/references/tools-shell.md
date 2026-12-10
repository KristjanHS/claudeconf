# Tools — shell

shellcheck from PATH; tree-sitter via `uvx`; ast-grep and jscpd from `$T` = `~/.cache/ai-debt-sweep/tools-<lockhash>/node_modules/.bin`.
Missing tool → skipped-adapter row, never a silent 0. File set: `*.sh`, `*.bash`, extensionless files with a sh/bash shebang; exclude `.claude/`.

`B*` / `C-B*` = study tags (legend: [catalog.md](catalog.md)); shipped probes live in `<skill>/scripts/`, "not shipped" rows have none.
`C verdict` = measured on crash-dash (the `C-B*` runs). Language-agnostic rows (scc LOC, jscpd, comment probes): `tools-multi.md`.

| Tool@pin | Census invocation | Exemptions / filters | C verdict | Class |
|---|---|---|---|---|
| shellcheck@0.11.0 masked returns | `shellcheck -f json1 -o check-extra-masked-returns <files>` | keep SC2312 only inside `[ ]`/`[[ ]]`, assignments and `< <(…)`; drop it in echo/log/printf args | raw 20% → KEEP decision-context SC2312 only (C-B1) | swallowed-exception |
| shellcheck@0.11.0 legacy | `shellcheck -f json1 -i SC2006,SC2003,SC2002,SC2000 <files>` | — | N/A-0, fixture fires (C-B2, C-B6) | legacy-idioms, stdlib-reinvention |
| shellcheck@0.11.0 SC2154 | same pass | — | N/A-0 (C-B1) | hallucinated-internal-symbol |
| shellcheck@0.11.0 bats | `shellcheck -f json1 <*.bats>` → SC2314, SC2315 | — | not smoked; B5 ADOPT | test-smells |
| `sh_fn_metrics.py` | `uvx -q --with tree-sitter==0.26.0 --with tree-sitter-bash==0.25.1 python -I <skill>/scripts/sh_fn_metrics.py <files>` | emit a `<main>` record per file for top-level code; watermark key `file::fn@line`; T=15 | fn-level N/A-0 (max 11; fixture 25); `<main>`: 12 scripts >15, 1/1 judged TP, not sampled (C-B4a) | cognitive-complexity, long-function-file |
| `sh_fanin_probe.py` | not shipped (census deferred row) | behind `--trial`; trap-handler + control-flow exemptions; word-name collisions over-count fan-in (misses, never flags) | not smoked; B4b TRIAL | needless-indirection |
| `bats_smells.py` v2 | `python3 -I <skill>/scripts/bats_smells.py <bats dirs>` | resolves file-local oracle helpers; `run -N`/`run !` = checked; preflight subtracts existing test guards | not smoked (no bats in crash-dash); B5 ADOPT, v2 0 false positives on a real bats suite | test-smells (run-unchecked, no-oracle, skipped) |
| shfmt@3.14.1 | `uvx --from shfmt-py==4.2.0 shfmt -i 2 -l <files>` | only when the repo has a shfmt/`.editorconfig` formatter config | not smoked; B6 ADOPT | style-naming-drift |

## Porting notes (fix before reuse)

| Item | Fix |
|---|---|
| `sh_fn_metrics.py` | ships the `<main>` variant, not v1 (sees 14% of lines) |
| `gate_gaps.py` (not shipped) | before reuse: shellcheck disables only at file scope or `all`; one coverage-floor row per line; a floor at measured coverage is a ratchet |

## DROP

- DROP: shellcheck SC2310 — functions used as predicates on purpose (C-B1)
- DROP: `gate_gaps.py` as-is — 0/10 (C-B5)
- DROP: fakegreen `|| true` / `|| echo` / `|| exit 0` hits — all `low` severity, cleanup not checks (C-B5)
- DROP: shellmetrics, lizard for shell — stale / no shell parser (B4a)
