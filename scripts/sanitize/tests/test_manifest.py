from pathlib import Path

import pytest

import sanitize_lib as sl

VALID = """
repo = "demo"
tier = "A"
companion_var = "DEMO_PRIVATE"
drop_paths = ["notes.md"]
companion_paths = ["data/raw.csv"]

[[replace]]
pattern = "secret[0-9]+"
with = "REDACTED"

[[accept]]
step = "denylist"
rule = "ipv4"
path = "package-lock.json"
reason = "registry IP in lockfile"
"""


def _write(tmp_path, text, name="m.toml"):
    p = tmp_path / name
    p.write_text(text)
    return p


def test_valid_manifest_loads_with_defaults(tmp_path):
    m = sl.load_manifest(_write(tmp_path, VALID))
    assert (m["repo"], m["tier"], m["global_rewrites"]) == ("demo", "A", True)
    assert m["accept"][0]["reason"] == "registry IP in lockfile"


def test_example_manifest_loads_and_documents_every_key():
    example = Path(sl.__file__).with_name("manifest.example.toml")
    m = sl.load_manifest(example)
    assert m["repo"] == "example-app" and m["replace"] and m["accept"]
    text = example.read_text()
    for key in sl.TOP_KEYS | sl.REPLACE_KEYS | sl.ACCEPT_KEYS:
        assert f"\n{key} = " in text or f"[[{key}]]" in text, key


def test_absent_history_module_is_none_not_an_error(tmp_path, monkeypatch):
    monkeypatch.setattr(sl, "HISTORY_STEP", tmp_path / "absent.py")
    sl.history_step.cache_clear()
    try:
        assert sl.history_step() is None
    finally:
        sl.history_step.cache_clear()


@pytest.mark.parametrize(
    "old, new",
    [
        ('tier = "A"', 'tier = "C"'),
        ('tier = "A"', 'tier = "A"\nmirror = true'),
        ('reason = "registry IP in lockfile"', 'reason = "  "'),
        ('path = "package-lock.json"', 'path = "lib/[ab.json"'),
        ('companion_var = "DEMO_PRIVATE"\n', ""),
    ],
    ids=["tier-C", "unknown-key", "empty-reason", "bad-glob", "companion-no-var"],
)
def test_bad_manifest_is_input_error(tmp_path, old, new):
    assert old in VALID
    with pytest.raises(sl.InputError):
        sl.load_manifest(_write(tmp_path, VALID.replace(old, new)))


def test_companions_resolve_via_env_var(tmp_path):
    m = sl.load_manifest(_write(tmp_path, VALID))
    with pytest.raises(sl.InputError):
        sl.check_companions(m, {"DEMO_PRIVATE": str(tmp_path)})
    (tmp_path / "data").mkdir()
    (tmp_path / "data/raw.csv").write_text("x")
    sl.check_companions(m, {"DEMO_PRIVATE": str(tmp_path)})
    with pytest.raises(sl.InputError, match="DEMO_PRIVATE unset"):
        sl.check_companions(m, {})
    no_paths = VALID.replace('companion_paths = ["data/raw.csv"]\n', "")
    sl.check_companions(sl.load_manifest(_write(tmp_path, no_paths)), {})


def test_rewrites_skip_comments_and_reject_one_field_row(tmp_path):
    good = "# regex\trepl header\nfoo(\\d)\tbar\\1\n"
    [(rx, repl)] = sl.load_rewrites(_write(tmp_path, good, "r.tsv"))
    assert rx.sub(repl, "foo7") == "bar7"
    with pytest.raises(sl.InputError):
        sl.load_rewrites(_write(tmp_path, good + "lonely\n", "r.tsv"))


def test_terms_keep_line_numbers_and_drop_comments(tmp_path):
    p = _write(tmp_path, "# header\nalpha\n\nbeta  # trailing\n", "t.txt")
    assert sl.load_terms(p) == [(2, "alpha"), (4, "beta")]
    with pytest.raises(sl.InputError, match="no terms"):
        sl.load_terms(_write(tmp_path, "# header\n\n  # x\n", "t.txt"))
