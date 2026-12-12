import gzip
import io
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

import fixture
import gate

GATE = Path(gate.__file__)
TERMS = Path(fixture.__file__).with_name("fixture-terms.txt")


@pytest.fixture(scope="module")
def dirty(tmp_path_factory):
    return fixture.build(tmp_path_factory.mktemp("dirty"))


def _gate(env, *args, gate=GATE):
    return subprocess.run(
        [sys.executable, str(gate), *args, "--denylist", str(TERMS)],
        env=env,
        capture_output=True,
        text=True,
    )


def test_gate_fails_on_every_planted_hit_without_printing_it(env, dirty, core):
    """Gate alone (no optional module installed): every other planted hit still fires."""
    r = _gate(env, dirty, gate=core / "gate.py")
    assert r.returncode == 1, r.stderr
    done = re.findall(r"^gate: \[\d+s\] (.+) done \(", r.stderr, re.M)
    assert done == ["mirror", "history scan", "gitleaks history", "gitleaks text"]
    lines = r.stdout.splitlines()
    assert any(
        ln.startswith("gitleaks config.py ") and ln.endswith(" api-key-hex32")
        for ln in lines
    )
    for hit in (
        "notes.md \\S+ term#1",
        "paths.txt \\S+ path",
        "<commit-msg> \\S+ term#1",
        "<ref> \\S+ term#1",
        "<redacted:[0-9a-f]{8}> - term#1",
    ):
        assert any(re.fullmatch(f"denylist {hit}", ln) for ln in lines), hit
    for path in ("data.xlsx", "data.bak"):
        assert any(re.fullmatch(f"office {path} \\S+ term#1", ln) for ln in lines)
    assert "history-policy: not installed" in lines and lines[-1] == "gate: FAIL (10)"
    assert not any(ln.startswith("history-policy ") for ln in lines)
    assert fixture.TERM not in r.stdout and fixture.KEY not in r.stdout


def test_unset_denylist_is_input_error(env, dirty):
    assert "SANITIZE_DENYLIST" not in env
    r = subprocess.run(
        [sys.executable, str(GATE), dirty], env=env, capture_output=True, text=True
    )
    assert r.returncode == 2, r.stdout + r.stderr
    assert "--denylist PATH or env SANITIZE_DENYLIST required" in r.stderr
    assert r.stdout == ""


@pytest.mark.parametrize("via", ["flag", "env"])
def test_gitleaks_config_is_selectable(env, tmp_path, via):
    (cfg := tmp_path / "probe.toml").write_text(
        "[[rules]]\nid = \"zq-probe\"\nregex = '''zqprobe[0-9]{8}'''\n"
    )
    (tmp_path / "d").mkdir()
    (tmp_path / "d" / "f.txt").write_text("token zqprobe12345678\n")
    if via == "flag":
        r = _gate(env, "--dir", str(tmp_path / "d"), "--gitleaks-config", str(cfg))
    else:
        r = _gate(
            {**env, "SANITIZE_GITLEAKS_CONFIG": str(cfg)}, "--dir", str(tmp_path / "d")
        )
    assert r.returncode == 1, r.stdout + r.stderr
    assert "gitleaks f.txt - zq-probe" in r.stdout.splitlines()
    default = _gate(env, "--dir", str(tmp_path / "d"))
    assert (default.returncode, default.stdout.splitlines()[-1]) == (0, "gate: PASS")


def test_missing_gitleaks_config_is_input_error(env, tmp_path):
    (tmp_path / "d").mkdir()
    (tmp_path / "d" / "a.txt").write_text("x\n")
    missing = tmp_path / "absent.toml"
    r = _gate(env, "--dir", str(tmp_path / "d"), "--gitleaks-config", str(missing))
    assert r.returncode == 2, r.stdout + r.stderr
    assert f"--gitleaks-config {missing}: not a file" in r.stderr


def test_default_gitleaks_config_prefers_a_sibling_local_config(env, core, tmp_path):
    """core ships no gitleaks-private.toml -> public default; a sibling one becomes the default."""
    (d := tmp_path / "d").mkdir()
    (d / "f.txt").write_text("token zqprobe12345678\n")
    local = tmp_path / "scripts" / "sanitize"
    shutil.copytree(core, local)
    (local / "gitleaks-private.toml").write_text(
        "[[rules]]\nid = \"zq-probe\"\nregex = '''zqprobe[0-9]{8}'''\n"
    )
    pub = _gate(env, "--dir", str(d), gate=core / "gate.py")
    loc = _gate(env, "--dir", str(d), gate=local / "gate.py")
    assert (pub.returncode, pub.stdout.splitlines()[-1]) == (0, "gate: PASS")
    assert loc.returncode == 1, loc.stdout + loc.stderr
    assert "gitleaks f.txt - zq-probe" in loc.stdout.splitlines()


def test_manifest_accept_drops_only_its_hit(env, dirty, tmp_path):
    m = tmp_path / "m.toml"
    m.write_text(
        'repo = "fx"\ntier = "A"\n[[accept]]\nstep = "denylist"\nrule = "path"\n'
        'path = "paths.*"\nreason = "fixture home path"\n'
        '[[accept]]\nstep = "office"\nrule = "term#1"\npath = "*.xlsx"\nreason = "x"\n'
    )
    r = _gate(env, dirty, "--manifest", str(m))
    lines = r.stdout.splitlines()
    assert "denylist: 4 hit(s)" in lines and "office: 1 hit(s)" in lines


def test_gate_passes_clean_history(env, tmp_path):
    r = _gate(env, fixture.build(tmp_path, clean=True))
    assert (r.returncode, r.stdout.splitlines()[-1]) == (0, "gate: PASS"), (
        r.stdout + r.stderr
    )


def test_non_bare_path_is_input_error(env, dirty, tmp_path):
    subprocess.run(["git", "init", "-q", "--bare", str(tmp_path)], env=env, check=True)
    r = _gate({**env, "GIT_DIR": str(tmp_path)}, dirty.removeprefix("file://"))
    assert r.returncode == 2 and "not a bare repository" in r.stderr


@pytest.mark.parametrize("url", [False, True], ids=["path", "file-url"])
def test_empty_repo_is_input_error(env, tmp_path, url):
    subprocess.run(["git", "init", "-q", "--bare", str(tmp_path / "e.git")], check=True)
    r = _gate(env, f"file://{tmp_path}/e.git" if url else str(tmp_path / "e.git"))
    assert r.returncode == 2 and "no refs or no commits" in r.stderr


def test_every_tag_object_is_scanned(env, tmp_path):
    r = fixture._Repo(tmp_path / "r")
    r.commit("c", fixture.AT)
    r.git("tag", "-a", "inner", "-m", f"inner {fixture.TERM}")
    r.git("tag", "-a", "outer", "-m", "outer", "inner")
    r.git("tag", "-a", "side", "-m", "side", who=f"{fixture.TERM}@x.test")
    inner, side = r.git("rev-parse", "inner")[:12], r.git("rev-parse", "side")[:12]
    r.git("update-ref", "refs/keep/side", "side")
    r.git("tag", "-d", "inner", "side")
    lines = _gate(env, f"file://{r.path}").stdout.splitlines()
    for hit in (
        f"denylist <tag> {inner} term#1",
        f"denylist <ident> {side} term#1",
    ):
        assert hit in lines, hit


def test_missing_gitleaks_is_input_error(env, dirty, tmp_path):
    (tmp_path / "git").symlink_to(shutil.which("git") or "git")
    r = _gate({**env, "PATH": str(tmp_path)}, dirty)
    assert r.returncode == 2 and "missing tool(s): gitleaks" in r.stderr


def test_missing_object_and_crash_are_errors(dirty):
    with pytest.raises(gate.sl.InputError, match="missing"):
        list(gate.read_blobs(dirty.removeprefix("file://") + "/.git", ["0" * 40]))
    assert gate.run(lambda: int("x")) == 2


def test_gitleaks_sees_allow_comments_renames_and_evil_merges(tmp_path):
    r = fixture._Repo(tmp_path / "r")
    r.commit(
        "a",
        fixture.AT,
        files={"a.py": f'api_key = "{fixture.KEY}"  # gitleaks:allow\n'},
    )
    r.git("mv", "a.py", "b.py")
    r.commit("mv", fixture.AT)
    r.git("switch", "-q", "-c", "side")
    r.commit("side", fixture.AT)
    r.git("switch", "-q", "main")
    r.git("merge", "-q", "--no-ff", "--no-commit", "side")
    r.commit("evil merge", fixture.AT, files={"c.py": f'api_key = "{fixture.KEY}"\n'})
    hits = gate.gitleaks_hits(str(r.path), str(tmp_path))
    assert {h[1] for h in hits} == {"a.py", "b.py", "c.py"}


def test_ident_is_scanned(tmp_path):
    r = fixture._Repo(tmp_path / "r")
    sha = r.commit("c", fixture.AT, who=f"{fixture.TERM}@fixture.test")
    hits, _ = gate.scan_history(
        str(r.path / ".git"), gate.term_rules([(1, fixture.TERM)])
    )
    assert hits == {("denylist", "<ident>", sha[:12], "term#1")}


def test_gitleaks_sees_messages_binaries_and_zip_members(env, tmp_path):
    key = f'api_key = "{fixture.KEY}"\n'
    r = fixture._Repo(tmp_path / "r")
    r.commit(
        f"c {key}",
        fixture.AT,
        files={"n.bin": b"\x00\x01\x02" + key.encode(), "k.zip": _zip(a=key)},
    )
    lines = _gate(env, f"file://{r.path}").stdout.splitlines()
    for path in ("<commit-msg>", "n.bin", "k.zip"):
        assert any(
            re.fullmatch(f"gitleaks {path} \\S+ api-key-hex32", ln) for ln in lines
        ), path
    assert any(re.fullmatch(r"office n\.bin \S+ office-unreadable", ln) for ln in lines)


def test_dir_mode_scans_plain_files(env, tmp_path):
    (tmp_path / "clean").mkdir()
    (tmp_path / "clean" / "a.txt").write_text("nothing here\n")
    (tmp_path / "dirty").mkdir()
    (tmp_path / "dirty" / "a.xlsx").write_bytes(fixture.xlsx(fixture.TERM))
    clean = _gate(env, "--dir", str(tmp_path / "clean"))
    dirty = _gate(env, "--dir", str(tmp_path / "dirty"))
    assert (clean.returncode, dirty.returncode) == (0, 1), clean.stderr + dirty.stderr
    assert "office a.xlsx - term#1" in dirty.stdout.splitlines()


@pytest.mark.parametrize(
    "members, comment",
    [({f"{fixture.TERM}.txt": "x"}, b""), ({"a.txt": "x"}, fixture.TERM.encode())],
    ids=["member-name", "zip-comment"],
)
def test_zip_names_and_comment_are_scanned(members, comment):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in members.items():
            z.writestr(name, data)
        z.comment = comment
    rules = gate.term_rules([(1, fixture.TERM)])
    assert gate.blob_hits({"f"}, "0" * 12, buf.getvalue(), rules) == {
        ("office", "f", "0" * 12, "term#1")
    }


@pytest.mark.parametrize(
    "text, rules",
    [
        ("host 10.1.2.3 here", {"ipv4"}),
        ("bind 0.0.0.0 and 127.0.0.1", set()),
        ("version 1.2.3.400", set()),
        ("docs 192.0.2.0 198.51.100.7 203.0.113.255", set()),
        ("next to doc 192.0.3.1", {"ipv4"}),
        ("next to doc 198.51.101.1", {"ipv4"}),
        ("next to doc 203.0.114.1", {"ipv4"}),
        ("below doc 192.0.1.255", {"ipv4"}),
        ("below doc 198.51.99.255", {"ipv4"}),
        ("below doc 203.0.112.1", {"ipv4"}),
        ("doc 192.0.2.1 beside private 10.0.0.5", {"ipv4"}),
        ("leading zero 192.0.2.01", {"ipv4"}),
        ("C:\\Users\\x\\f", {"path"}),
        ('"C:\\\\Users\\\\name\\\\"', {"path"}),
        ("c:\\users\\name", {"path"}),
        ("cd /" + "home/name", {"path"}),
        ("/" + "Users/name/x", {"path"}),
        ("\\\\wsl$\\Ubuntu\\" + "home\\name\\f", {"path"}),
        ("~/.claude/projects/-" + "home-name-projects-x", {"path"}),
        ('"\\\\\\\\wsl$\\\\U\\\\' + 'home\\\\\\\\name\\\\\\\\"', {"path"}),
        ("\\\\wsl$\\U\\" + "Home\\name\\x", {"path"}),
        ("/homepage/x and GET /api/users/7/", set()),
        ("a-home-run and -home- alone", set()),
        ("\\\\" + "home\\\\<you>\\\\ and -" + "home-<you>-x", set()),
        ("acme_ZQFIXTURECORP and ZQFIXTURECORP.", {"term#1"}),
    ],
)
def test_text_rules(text, rules):
    assert gate.text_hits(text, gate.term_rules([(1, fixture.TERM)])) == rules


def test_regex_term_lines():
    rules = gate.term_rules([(1, fixture.TERM), (2, r"re:zq\d+ units|zqalt")])
    assert gate.text_hits("has ZQ12 units", rules) == {"term#2"}
    assert gate.text_hits("xzq12 units, zqalto, re:zq", rules) == set()
    with pytest.raises(gate.sl.InputError, match="line 3"):
        gate.term_rules([(3, "re:(")])


def _zip(**members):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in members.items():
            z.writestr(name, data)
    return buf.getvalue()


@pytest.mark.parametrize(
    "data",
    [
        fixture.xlsx(fixture.TERM),
        _zip(**{"word/embeddings/x.xlsx": fixture.xlsx(fixture.TERM)}),
    ],
    ids=["xlsx", "nested-xlsx"],
)
def test_container_term_is_found_by_content_not_path(data):
    assert fixture.TERM.encode() not in data
    assert gate.blob_hits(
        {"d.bak"}, "0" * 12, data, gate.term_rules([(1, fixture.TERM)])
    ) == {("office", "d.bak", "0" * 12, "term#1")}


@pytest.mark.parametrize(
    "data",
    [
        b"%PDF-broken",
        b"PK\x03\x04broken",
        gzip.compress(b"x"),
        _zip(a=gzip.compress(b"x")),
        b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + fixture.TERM.encode("utf-16-le"),
        _zip(**{"xl/vbaProject.bin": b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"}),
        b"\x28\xb5\x2f\xfd" + fixture.TERM.encode(),
        b"MZ\x90\x00\x03\x00" + fixture.TERM.encode(),
        b"\xff\xfe\x00",
    ],
    ids=[
        "pdf",
        "zip",
        "gzip",
        "gzip-in-zip",
        "ole2",
        "ole2-in-xlsm",
        "zstd",
        "mz",
        "bad-utf16",
    ],
)
def test_uninspectable_container_is_unreadable_hit(data):
    assert gate.blob_hits({"f"}, "0" * 12, data, []) == {
        ("office", "f", "0" * 12, "office-unreadable")
    }


@pytest.mark.parametrize(
    "data, hits",
    [
        (b"\xff\xfe" + f"x {fixture.TERM}\n".encode("utf-16-le"), {"term#1"}),
        (f"x {fixture.TERM}\n".encode(), {"term#1"}),
        (_zip(**{"word/media/a.png": b"\x89PNG\r\n\x1a\n\x00\x00"}), set()),
    ],
    ids=["utf16-bom", "utf8", "nul-member"],
)
def test_text_blob_is_scanned_under_denylist(data, hits):
    rules = gate.term_rules([(1, fixture.TERM)])
    assert gate.blob_hits({"f"}, "0" * 12, data, rules) == {
        ("denylist", "f", "0" * 12, h) for h in hits
    }


@pytest.mark.parametrize("alter", ["replace", "grafts"])
def test_altered_history_is_input_error_and_replace_cannot_hide_a_blob(
    env, tmp_path, alter
):
    r = fixture._Repo(tmp_path / "r")
    sha = r.commit(
        "c",
        fixture.AT,
        files={"k.py": f'api_key = "{fixture.KEY}"  # {fixture.TERM}\n'},
    )
    blob = r.git("rev-parse", "HEAD:k.py")
    clean = r.git("hash-object", "-w", "--stdin", "--path", "k.py", input="x\n")
    src = f"file://{r.path}"
    if alter == "replace":
        r.git("replace", blob, clean)
        hits, _ = gate.scan_history(
            str(r.path / ".git"), gate.term_rules([(1, fixture.TERM)])
        )
        assert ("denylist", "k.py", blob[:12], "term#1") in hits
        assert ("gitleaks", "k.py", sha[:12], "api-key-hex32") in gate.gitleaks_hits(
            str(r.path), str(tmp_path)
        )
    else:
        src = str(tmp_path / "m.git")
        r.git("clone", "-q", "--mirror", str(r.path), src)
        (tmp_path / "m.git" / "info" / "grafts").write_text(f"{sha}\n")
    g = _gate(env, src)
    assert g.returncode == 2 and "history is altered" in g.stderr, g.stdout + g.stderr


def test_gitleaks_sees_default_allowlisted_paths_and_tag_only_blobs(env, tmp_path):
    key = f'api_key = "{fixture.KEY}"\n'
    r = fixture._Repo(tmp_path / "r")
    (r.path / "node_modules").mkdir()
    r.commit(
        "c", fixture.AT, files={"node_modules/x.js": key, "package-lock.json": key}
    )
    r.git("tag", "loose", r.git("hash-object", "-w", "--stdin", input="x " + key))
    lines = _gate(env, f"file://{r.path}").stdout.splitlines()
    missing = [
        p
        for p in ("node_modules/x.js", "package-lock.json", "-")
        if not any(
            re.fullmatch(f"gitleaks {re.escape(p)} \\S+ api-key-hex32", ln)
            for ln in lines
        )
    ]
    assert missing == []


def test_gitlink_path_names_are_scanned(tmp_path):
    r = fixture._Repo(tmp_path / "r")
    sub = r.commit("c", fixture.AT)
    r.git("update-index", "--add", "--cacheinfo", f"160000,{sub},{fixture.TERM}-sub")
    r.commit("sub", fixture.AT)
    hits, _ = gate.scan_history(
        str(r.path / ".git"), gate.term_rules([(1, fixture.TERM)])
    )
    assert hits == {("denylist", f"{fixture.TERM}-sub", "-", "term#1")}


def test_raw_commit_headers_are_scanned(tmp_path):
    r = fixture._Repo(tmp_path / "r")
    r.commit("c", fixture.AT)
    raw = r.git("cat-file", "commit", "HEAD").replace(
        "\n\n", f'\nmergetag object x\n {fixture.TERM} api_key = "{fixture.KEY}"\n\n', 1
    )
    sha = r.git("hash-object", "-t", "commit", "-w", "--stdin", input=raw + "\n")
    r.git("update-ref", "refs/heads/main", sha)
    hits, leaks = gate.scan_history(
        str(r.path / ".git"), gate.term_rules([(1, fixture.TERM)])
    )
    assert hits == {("denylist", "<commit-msg>", sha[:12], "term#1")}
    assert (
        "gitleaks",
        "<commit-msg>",
        sha[:12],
        "api-key-hex32",
    ) in gate.gitleaks_text_hits(leaks, str(tmp_path))


@pytest.mark.parametrize("kind", ["file", "dir"])
def test_dir_mode_symlink_is_input_error(env, tmp_path, kind):
    (tmp_path / "d" / "sub").mkdir(parents=True)
    (tmp_path / "d" / "a.txt").write_text("x\n")
    target = tmp_path / "d" / ("a.txt" if kind == "file" else "sub")
    (tmp_path / "d" / "link").symlink_to(target)
    r = _gate(env, "--dir", str(tmp_path / "d"))
    assert r.returncode == 2 and "symlink" in r.stderr, r.stdout + r.stderr


def test_utf16le_member_without_bom_is_scanned():
    data = _zip(**{"a.txt": f"x {fixture.TERM}\n".encode("utf-16-le")})
    rules = gate.term_rules([(1, fixture.TERM)])
    assert gate.blob_hits({"f"}, "0" * 12, data, rules) == {
        ("office", "f", "0" * 12, "term#1")
    }


def _pdf(text, author):
    """Minimal one-page PDF; strings hex-encoded so the term never appears raw."""
    hx = lambda t: "<" + t.encode().hex() + ">"  # noqa: E731
    stream = f"BT /F1 18 Tf 20 100 Td {hx(text)} Tj ET"
    objs = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 144] /Contents 4 0 R"
        " /Resources << /Font << /F1 5 0 R >> >> >>",
        f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        f"<< /Author {hx(author)} >>",
    ]
    out, offs = "%PDF-1.4\n", []
    for n, o in enumerate(objs, 1):
        offs.append(len(out))
        out += f"{n} 0 obj\n{o}\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n"
    out += "".join(f"{o:010d} 00000 n \n" for o in offs)
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R /Info 6 0 R >>\n"
    return f"{out}startxref\n{xref}\n%%EOF\n".encode()


@pytest.mark.parametrize(
    "text, author",
    [(f"x {fixture.TERM}", "me"), ("x", fixture.TERM)],
    ids=["page", "author"],
)
def test_pdf_text_and_info_are_scanned(text, author):
    data = _pdf(text, author)
    assert fixture.TERM.lower().encode() not in data.lower()
    for cmd in (["pdftotext", "-", "-"], ["pdfinfo", "-"]):
        r = subprocess.run(cmd, input=data, capture_output=True)
        assert r.returncode == 0 and not r.stderr, (cmd, r.stderr)
    rules = gate.term_rules([(1, fixture.TERM)])
    assert gate.blob_hits({"f"}, "0" * 12, data, rules) == {
        ("office", "f", "0" * 12, "term#1")
    }
