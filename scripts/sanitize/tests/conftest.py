import os
import shutil
import sys
from pathlib import Path

import pytest

SANITIZE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SANITIZE))

import fixture  # noqa: E402

# the gate + runner and what they read; nothing optional rides along
CORE = ("gate.py", "rewrite.py", "sanitize_lib.py", "gitleaks.toml")


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    gc = tmp_path_factory.mktemp("cfg") / "gitconfig"
    gc.write_text(f"[user]\n\temail = {fixture.OWN}\n")
    e = {**os.environ, "GIT_CONFIG_GLOBAL": str(gc), "GIT_CONFIG_NOSYSTEM": "1"}
    e.pop("GIT_DIR", None)
    for k in ("SANITIZE_DENYLIST", "SANITIZE_REWRITES", "SANITIZE_GITLEAKS_CONFIG"):
        e.pop(k, None)
    return e


@pytest.fixture(scope="session")
def core(tmp_path_factory):
    """CORE alone, laid out as <tmp>/scripts/sanitize/ so the lib's repo-relative paths resolve to nothing."""
    d = tmp_path_factory.mktemp("core") / "scripts" / "sanitize"
    d.mkdir(parents=True)
    for n in CORE:
        shutil.copy2(SANITIZE / n, d / n)
    return d
