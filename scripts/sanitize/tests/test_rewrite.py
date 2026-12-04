import re
import subprocess
import sys
from pathlib import Path

import pytest

import fixture
import rewrite

HERE = Path(__file__).resolve().parent
REWRITE = Path(rewrite.__file__)
MANIFEST = HERE / "fixture.toml"
TERMS = HERE / "fixture-terms.txt"
REWRITES = HERE / "fixture-rewrites.tsv"


@pytest.fixture(scope="module")
def url(tmp_path_factory):
    return fixture.build(tmp_path_factory.mktemp("rewrite"))


def _run(
    env, url, out, manifest=MANIFEST, cwd=None, extra=(), rewrites=REWRITES, rw=REWRITE
):
    cmd = [sys.executable, str(rw), "--manifest", str(manifest), url]
    cmd += ["--out", str(out), "--denylist", str(TERMS), *extra]
    cmd += ["--rewrites", str(rewrites)] if rewrites else []
    return subprocess.run(cmd, env=env, capture_output=True, text=True, cwd=cwd)


def _git(env, repo, *a):
    cmd = ["git", "-C", str(repo), *a]
    return subprocess.run(cmd, env=env, capture_output=True, text=True)


def _manifest(tmp_path, old, new, extra=""):
    p = tmp_path / "m.toml"
    text = MANIFEST.read_text()
    assert old in text, old
    p.write_text(text.replace(old, new) + extra)
    return p


@pytest.fixture(scope="module")
def clean(env, url, tmp_path_factory):
    out = tmp_path_factory.mktemp("clean") / "out.git"
    return out, _run(env, url, out, extra=("--map-out", str(out.parent / "map.tsv")))


def test_runner_scrubs_fixture_to_a_passing_gate(clean):
    out, r = clean
    assert r.returncode == 0, r.stdout + r.stderr
    assert re.search(r"^rewrite: \d+ -> \d+ commits, \d+ refs$", r.stdout, re.M)
    assert "gate: PASS" in r.stdout


def test_runner_leaves_no_remote(env, clean):
    out, _ = clean
    remotes = subprocess.run(
        ["git", "-C", str(out), "remote"], env=env, capture_output=True, text=True
    )
    assert remotes.returncode == 0 and remotes.stdout == ""


def _map_and_subjects(env, url, out):
    cmap = dict(
        ln.split("\t") for ln in (out.parent / "map.tsv").read_text().splitlines()
    )
    log = _git(env, url.removeprefix("file://"), "log", "--all", "--format=%H%x00%s")
    return cmap, dict(ln.split("\0") for ln in log.stdout.splitlines())


def test_map_out_sends_src_commits_to_out_commits(env, url, clean):
    out, _ = clean
    cmap, subj = _map_and_subjects(env, url, out)
    # only the root commit, emptied by drop_paths, is pruned
    assert {subj[c] for c in subj.keys() - cmap.keys()} == {f"init {fixture.TERM}"}
    assert [
        n for n in set(cmap.values()) if _git(env, out, "cat-file", "-e", n).returncode
    ] == []


def test_core_runner_skips_the_absent_history_step(env, url, core, tmp_path):
    """Runner alone (no history step or history-policy module beside it): scrub + gate, map 1:1."""
    out = tmp_path / "out.git"
    extra = ("--map-out", str(tmp_path / "map.tsv"))
    r = _run(env, url, out, extra=extra, rw=core / "rewrite.py")
    assert r.returncode == 0, r.stdout + r.stderr
    lines = r.stdout.splitlines()
    assert "rewrite: history_rewrite.py not installed, step skipped" in lines
    assert "history-policy: not installed" in lines and lines[-1] == "gate: PASS"
    cmap, subj = _map_and_subjects(env, url, out)
    assert {subj[c] for c in subj.keys() - cmap.keys()} == {f"init {fixture.TERM}"}
    assert len(set(cmap.values())) == len(cmap)  # nothing absorbed
    assert _git(env, out, "rev-list", "--all", "--count").stdout.strip() == str(
        len(cmap)
    )


def test_kept_xlsx_fails_the_office_step(env, url, tmp_path):
    m = _manifest(tmp_path, '"data.xlsx", ', "")
    r = _run(env, url, tmp_path / "out.git", m)
    assert r.returncode == 1, r.stdout + r.stderr
    assert re.search(r"^office: [1-9]\d* hit\(s\)$", r.stdout, re.M)


@pytest.mark.parametrize("global_rewrites, code", [("true", 2), ("false", 0)])
def test_global_rewrites_without_rewrites_exits_2(
    env, url, tmp_path, global_rewrites, code
):
    m = _manifest(
        tmp_path, 'tier = "A"\n', f'tier = "A"\nglobal_rewrites = {global_rewrites}\n'
    )
    r = _run(env, url, tmp_path / "out.git", m, rewrites=None)
    assert r.returncode == code, r.stdout + r.stderr
    needs = "--rewrites PATH or env SANITIZE_REWRITES required"
    assert (needs in r.stderr) == (code == 2)
    assert (tmp_path / "out.git").exists() == (code == 0)


def test_existing_out_exits_2(env, url, tmp_path):
    (tmp_path / "out.git").mkdir()
    (sentinel := tmp_path / "out.git" / "keep").write_text("x")
    assert _run(env, url, tmp_path / "out.git").returncode == 2
    assert sentinel.exists()


def test_relative_out_lands_under_the_cwd(env, url, tmp_path):
    r = _run(env, url, "sub/out.git", cwd=tmp_path)
    assert r.returncode == 0, r.stdout + r.stderr
    assert (tmp_path / "sub/out.git/HEAD").is_file()
    assert not (tmp_path / "sub/sub").exists()


def test_colliding_ref_names_exit_2(env, url, tmp_path):
    src = tmp_path / "src.git"
    subprocess.run(
        ["git", "clone", "-q", "--mirror", url, str(src)], env=env, check=True
    )
    # maps onto the fixture's own `rename-<TERM>` branch under the term rule
    git = ["git", "-C", str(src), "branch", "rename-REDACTED", "main"]
    subprocess.run(git, env=env, check=True)
    r = _run(env, str(src), tmp_path / "out.git")
    assert r.returncode == 2, r.stdout + r.stderr
    assert "collide refs" in r.stderr


def test_pull_notes_and_remote_tracking_refs_are_dropped(env, url, tmp_path):
    """A mirror of a local working clone carries refs/remotes/origin/*, which
    filter-repo would migrate onto refs/heads/*; the runner drops them first."""
    src = tmp_path / "src.git"
    subprocess.run(
        ["git", "clone", "-q", "--mirror", url, str(src)], env=env, check=True
    )
    who = {f"GIT_{r}_NAME": "me" for r in ("AUTHOR", "COMMITTER")}
    for a in (
        ["update-ref", "refs/pull/1/head", "main"],
        ["notes", "add", "-m", "x"],
        ["update-ref", "refs/remotes/origin/main", "main"],
        ["symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main"],
    ):
        subprocess.run(["git", "-C", str(src), *a], env={**env, **who}, check=True)
    r = _run(env, str(src), tmp_path / "out.git")
    assert r.returncode == 0, r.stdout + r.stderr
    git = ["git", "-C", str(tmp_path / "out.git"), "for-each-ref"]
    left = subprocess.run(
        [*git, "refs/pull", "refs/notes", "refs/remotes"],
        env=env,
        text=True,
        capture_output=True,
        check=True,
    )
    assert left.stdout == ""


def test_drift_names_only_the_ref_whose_tree_changed(env, url, tmp_path):
    m = tmp_path / "m.git"
    subprocess.run(["git", "clone", "-q", "--mirror", url, str(m)], env=env, check=True)
    before = rewrite.trees(m)
    assert rewrite.drift(before, rewrite.trees(m)) == []
    who = {f"GIT_{r}_NAME": "me" for r in ("AUTHOR", "COMMITTER")}

    def git(*a):
        cmd = ["git", "-C", str(m), *a]
        r = subprocess.run(cmd, env={**env, **who}, check=True, capture_output=True)
        return r.stdout.decode().strip()

    empty = git("hash-object", "-t", "tree", "/dev/null")
    git("update-ref", "refs/heads/main", git("commit-tree", empty, "-m", "drift"))
    assert rewrite.drift(before, rewrite.trees(m)) == ["refs/heads/main"]


def test_replace_refs_are_dropped(env, url, tmp_path):
    src = tmp_path / "src.git"
    subprocess.run(
        ["git", "clone", "-q", "--mirror", url, str(src)], env=env, check=True
    )
    who = {**env, **{f"GIT_{r}_NAME": "me" for r in ("AUTHOR", "COMMITTER")}}

    def git(*a, e=env):
        cmd = ["git", "-C", str(src), *a]
        r = subprocess.run(cmd, env=e, check=True, capture_output=True, text=True)
        return r.stdout.strip()

    empty = git("hash-object", "-w", "-t", "tree", "/dev/null")
    git("replace", "main", git("commit-tree", empty, "-m", "fake", e=who))
    r = _run(env, str(src), out := tmp_path / "out.git")
    assert r.returncode == 0, r.stdout + r.stderr
    left = subprocess.run(
        ["git", "-C", str(out), "for-each-ref", "refs/replace"],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert left.stdout == ""
