# Contributing

Open an issue first for anything larger than a typo or a small fix, so we can agree on the
approach before you spend time on it.

## Running the checks

```sh
make test
```

This runs shellcheck and ruff, the pytest suite, a private-path scan, a drift check against the
source repo (skipped when that repo isn't on disk) and a staleness check on the README cost
table. It needs `shellcheck`, `ruff`, `pytest`, `pyyaml` and the extra tools that
[`tests.yml`](.github/workflows/tests.yml) installs.

## Changes under `.claude/`

The files under `.claude/` are published from a private source repo, listed in
[`sync-manifest.txt`](sync-manifest.txt). A pull request that touches them is welcome, but I
apply it to the source and sync it back here, so it lands as my commit and not a merge.

Everything else (`scripts/`, `tests/`, `hooks/`, `bin/`, `docs/`, the README) lives here and
merges the usual way.
