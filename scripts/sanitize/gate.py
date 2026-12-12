#!/usr/bin/env python3
"""Pre-publish scan gate over a bare mirror.

gate.py SRC|--dir PATH --denylist P [--manifest M] [--gitleaks-config C] [--keep]   SRC = URL (mirror-cloned) or bare repo path
--denylist falls back to env SANITIZE_DENYLIST (neither -> exit 2); --gitleaks-config to SANITIZE_GITLEAKS_CONFIG, then gitleaks-private.toml beside this file if present, else gitleaks.toml
exit 0 clean, 1 any hit, 2 tool/input error; hit = `<step> <path> <obj12> <rule>`, matched text never printed
the history-policy step is optional: its module absent -> `history-policy: not installed`, step skipped (not a hit)
stderr carries `gate: [<secs>s] <step> start|done` progress — run long gates as `set -o pipefail; … 2>&1 | tee LOG | tail -20` (exit = gate's), follow with `tail -f LOG`
"""

import argparse
import fnmatch
import hashlib
import html
import io
import ipaddress
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
import zlib

import sanitize_lib as sl

TOOLS = ("git", "gitleaks", "pdftotext", "pdfinfo")
ZIP, PDF = (b"PK\x03\x04", b"PK\x05\x06"), b"%PDF-"
# gzip, bzip2, xz, 7z, zstd, OLE2 (.doc/.xls, .xlsm vbaProject.bin): never inspected -> office-unreadable;
# any other top-level blob with a NUL in its first SNIFF bytes and no UTF-16 BOM is likewise unreadable
OPAQUE = re.compile(
    rb"\x1f\x8b|BZh[1-9](?:1AY&SY|\x17rE8P\x90)|\xfd7zXZ\x00|7z\xbc\xaf\x27\x1c"
    rb"|\x28\xb5\x2f\xfd|\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
)
BOM16, SNIFF = (b"\xff\xfe", b"\xfe\xff"), 8192
RUNS = re.compile(
    rb"[\x20-\x7e\t]{6,}|(?:[\x20-\x7e\t]\x00){6,}"
)  # ASCII | UTF-16LE readable runs
MAX_DEPTH = 8
XML_TAG = re.compile(r"<[^>]*>")
ZIP_ERRORS = (
    zipfile.BadZipFile,
    zipfile.LargeZipFile,
    RuntimeError,
    NotImplementedError,
    EOFError,
    OSError,
    zlib.error,
)
# default config: an optional sibling GITLEAKS_LOCAL when present, else the public gitleaks.toml;
# gitleaks runs with cwd = ROOT, so a config's relative [extend] path resolves from ROOT
GITLEAKS_LOCAL = sl.ROOT / "scripts/sanitize/gitleaks-private.toml"
GITLEAKS_CFG = str(
    GITLEAKS_LOCAL
    if GITLEAKS_LOCAL.is_file()
    else sl.ROOT / "scripts/sanitize/gitleaks.toml"
)
OCTET = r"(?:25[0-5]|2[0-4]\d|1?\d?\d)"
IPV4 = re.compile(rf"(?<![\d.])(?:{OCTET}\.){{3}}{OCTET}(?!\.?\d)")
IPV4_OK = {"0.0.0.0", "127.0.0.1", "255.255.255.0", "255.255.255.255"}
# RFC 5737 documentation /24s also pass; a leading-zero form ipaddress rejects stays a hit
IPV4_DOC = [
    ipaddress.ip_network(n)
    for n in ("192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/24")
]
# optional step label; its module's `history` subcommand ends with a `<name> history: <n> ...` line
POLICY = "history-policy"
HISTORY_SUMMARY = re.compile(r"^\S+ history: \d+ ", re.M)
# POSIX + backslash (`\\wsl$\…\home\<u>`) homes, Windows drive homes, and the
# path-slug form `-home-<u>-` (e.g. ~/.claude/projects/-home-<u>-projects-x);
# the slug arm is generic by design — kebab false hits go to manifest [[accept]].
HOME = re.compile(
    r"[\\/](?:(?i:home)|Users)[\\/]+[A-Za-z0-9._-]+"
    r"|(?i:[a-z]:\\+users\\+)"
    r"|-home-[A-Za-z0-9._]+-"
)


def bare_env(gd=None):
    env = {k: v for k, v in os.environ.items() if k != "GIT_DIR"}
    # a replace ref must not swap a blob's content under the scan
    env["GIT_NO_REPLACE_OBJECTS"] = "1"
    return {**env, "GIT_DIR": gd} if gd else env


def git(gd, *a, inp=None):
    r = subprocess.run(["git", *a], input=inp, capture_output=True, env=bare_env(gd))
    if r.returncode:
        raise sl.InputError(
            f"git {' '.join(a)}: {r.stderr.decode(errors='replace').strip()}"
        )
    return r.stdout


def resolve(src, tmp):
    """Bare mirror path for SRC: an existing path must be bare; anything else is cloned --mirror into tmp."""
    if os.path.exists(src):
        r = subprocess.run(
            ["git", "-C", src, "rev-parse", "--is-bare-repository"],
            env=bare_env(),
            capture_output=True,
            text=True,
        )
        if r.stdout.strip() != "true":
            raise sl.InputError(f"{src}: not a bare repository")
        return os.path.abspath(src)
    git(None, "clone", "-q", "--mirror", src, f"{tmp}/mirror.git")
    return f"{tmp}/mirror.git"


def term_rules(terms):
    """Literal terms, or `re:<regex>` lines; both case-insensitive and word-bounded."""
    rules = []
    for n, t in terms:
        body = f"(?:{t[3:].strip()})" if t.startswith("re:") else re.escape(t)
        try:
            rx = re.compile(rf"(?<![A-Za-z0-9_]){body}(?![A-Za-z0-9_])", re.I)
        except re.error as e:
            raise sl.InputError(f"denylist line {n}: bad regex ({e})") from None
        rules.append((f"term#{n}", rx))
    return rules


def ipv4_ok(s):
    try:
        return s in IPV4_OK or any(ipaddress.ip_address(s) in n for n in IPV4_DOC)
    except ValueError:
        return False


def text_hits(text, rules):
    """Rule ids firing on text: denylist terms, home paths, non-trivial non-doc IPv4 literals."""
    out = {rid for rid, rx in rules if rx.search(text)}
    if HOME.search(text):
        out.add("path")
    if any(not ipv4_ok(m.group()) for m in IPV4.finditer(text)):
        out.add("ipv4")
    return out


def run_gitleaks(tmp, mode, target, *extra, cfg=GITLEAKS_CFG):
    report, empty = f"{tmp}/gitleaks-{mode}.json", f"{tmp}/empty-gitleaksignore"
    open(empty, "w").close()
    r = subprocess.run(
        [
            "gitleaks",
            mode,
            "--config",
            cfg,
            "--gitleaks-ignore-path",
            empty,
            "--ignore-gitleaks-allow",
            *extra,
            "--redact",
            "--no-banner",
            "--exit-code",
            "0",
            "--report-format",
            "json",
            "--report-path",
            report,
            target,
        ],
        cwd=sl.ROOT,
        capture_output=True,
        text=True,
        env=bare_env(),
    )
    if r.returncode or not os.path.exists(report):
        raise sl.InputError(f"gitleaks {mode} failed: {r.stderr.strip()[-400:]}")
    with open(report) as f:
        return json.load(f)


def gitleaks_hits(mirror, tmp, cfg=GITLEAKS_CFG):
    if os.path.exists(f"{mirror}/.gitleaksignore"):
        raise sl.InputError(f"{mirror}/.gitleaksignore would suppress findings")
    return {
        ("gitleaks", h["File"], h["Commit"][:12], h["RuleID"])
        for h in run_gitleaks(
            tmp, "git", mirror, "--log-opts=--all --no-renames -m", cfg=cfg
        )
    }


def gitleaks_text_hits(leaks, tmp, cfg=GITLEAKS_CFG):
    """`gitleaks dir` over text git mode cannot see; leaks = [(paths, obj12, text)], NULs stripped (gitleaks skips binary)."""
    d = f"{tmp}/text"
    os.makedirs(d)
    for n, (_, _, text) in enumerate(leaks):
        with open(f"{d}/{n}.txt", "w", encoding="utf-8", errors="replace") as f:
            f.write(text.replace("\0", ""))
    hits = set()
    for h in run_gitleaks(tmp, "dir", d, cfg=cfg):
        paths, obj, _ = leaks[int(os.path.basename(h["File"]).partition(".")[0])]
        hits |= {("gitleaks", p, obj, h["RuleID"]) for p in paths}
    return hits


def blob_paths(gd):
    """({blob: {paths}}, {gitlink paths}): every (blob, path) pair is added by some commit's raw diff (-m, root vs empty)."""
    out = git(
        gd,
        "rev-list",
        "--all",
        "--objects",
        "--filter=object:type=blob",
        "--filter-provided-objects",
    )
    paths, gitlinks = {}, set()
    for line in out.decode(errors="replace").splitlines():
        sha, _, path = line.partition(" ")
        paths.setdefault(sha, set()).update({path} - {""})
    raw = git(
        gd,
        "log",
        "--all",
        "-m",
        "--no-renames",
        "--raw",
        "--no-abbrev",
        "-z",
        "--format=",
    )
    toks = iter(raw.decode(errors="replace").split("\0"))
    for tok in toks:
        if tok.lstrip("\n").startswith(":"):
            _, mode, _, sha, _ = tok.lstrip("\n")[1:].split(" ")
            path = next(toks)
            if mode == "160000":
                gitlinks.add(path)
            elif sha.strip("0"):
                paths.setdefault(sha, set()).add(path)
    return paths, gitlinks


def read_blobs(gd, shas):
    buf = git(gd, "cat-file", "--batch", inp="".join(f"{s}\n" for s in shas).encode())
    i = 0
    while i < len(buf):
        nl = buf.index(b"\n", i)
        head = buf[i:nl].decode(errors="replace").split()
        if len(head) != 3:
            raise sl.InputError(f"git cat-file --batch: {' '.join(head)}")
        start = nl + 1
        yield head[0], buf[start : start + int(head[2])]
        i = start + int(head[2]) + 1


def is_container(data):
    return data.startswith((*ZIP, PDF)) or OPAQUE.match(data) is not None


def extract(data, depth=0):
    """Blob text: PDF via pdftotext, zip members (any depth, each decoded, XML tags stripped); None = uninspectable."""
    if data.startswith(PDF):
        rs = [
            subprocess.run([*cmd, "-"], input=data, capture_output=True)
            for cmd in (["pdftotext", "-"], ["pdfinfo"])
        ]
        if any(r.returncode for r in rs):
            return None
        return "\n".join(r.stdout.decode("utf-8", errors="replace") for r in rs)
    if OPAQUE.match(data) or (data.startswith(ZIP) and depth >= MAX_DEPTH):
        return None
    if not data.startswith(ZIP):
        if data.startswith(BOM16):
            try:
                text = data.decode("utf-16")
            except UnicodeDecodeError:
                return None
        elif not depth and b"\x00" in data[:SNIFF]:
            return None
        else:
            text = data.decode("utf-8", errors="replace")
            if b"\x00" in data:  # e.g. a UTF-16LE zip member without BOM
                text += "\n" + runs(data)
        # tags -> "" catches a term split across runs, tags -> " " keeps adjacent cells apart
        tagless = (html.unescape(XML_TAG.sub(sep, text)) for sep in ("", " "))
        return "\n".join([text, *tagless]) if depth else text
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            names = z.namelist()
            members = [z.read(n) for n in names]
            meta = "\n".join([*names, z.comment.decode("utf-8", errors="replace")])
    except ZIP_ERRORS:
        return None
    parts = [extract(m, depth + 1) for m in members]
    return None if None in parts else "\n".join([meta, *(p for p in parts if p)])


def runs(data):
    return "\n".join(
        m.group().decode("utf-16-le" if b"\x00" in m.group() else "ascii")
        for m in RUNS.finditer(data)
    )


def scan_blob(data, rules):
    """(step, rule ids, gitleaks text): containers (zip/PDF/opaque) + unreadables report under `office`, scanned
    raw AND extracted; the text (decoded, extracted or readable runs) feeds `gitleaks dir` for EVERY blob."""
    text, container = extract(data), is_container(data)
    if text is None:
        text = runs(data)
        return "office", {"office-unreadable"} | text_hits(text, rules), text
    if not container:
        return "denylist", text_hits(text, rules), text
    raw = data.decode("utf-8", errors="replace")
    return "office", text_hits(text, rules) | text_hits(raw, rules), text


def blob_hits(paths, sha, data, rules):
    step, rids, _ = scan_blob(data, rules)
    return {(step, p, sha[:12], rid) for p in paths for rid in rids}


def scan_history(gd, rules):
    """(text-rule hits, gitleaks leaks) over every blob, path, message, ident and ref of mirror gd."""
    hits, leaks, (paths, gitlinks) = set(), [], blob_paths(gd)
    for sha, data in read_blobs(gd, paths):
        where = paths[sha] or {"-"}
        step, rids, leak = scan_blob(data, rules)
        hits |= {(step, p, sha[:12], rid) for p in where for rid in rids}
        leaks.append((where, sha[:12], leak))
    for name in gitlinks.union(*paths.values()):
        hits |= {("denylist", name, "-", rid) for rid in text_hits(name, rules)}
    log = git(gd, "log", "--all", "--format=%H%x00%an%x00%ae%x00%cn%x00%ce%x00%B%x1e")
    for rec in log.decode(errors="replace").split("\x1e"):
        if "\x00" in rec:
            sha, *ident, msg = rec.strip("\n").split("\x00", 5)
            leaks.append(({"<commit-msg>"}, sha[:12], msg))
            hits |= {
                ("denylist", "<commit-msg>", sha[:12], r) for r in text_hits(msg, rules)
            }
            hits |= {
                ("denylist", "<ident>", sha[:12], r)
                for r in text_hits("\n".join(ident), rules)
            }
    # raw commit objects: mergetag/gpgsig/extra headers too; author/committer are the <ident> scan's
    for sha, data in read_blobs(gd, git(gd, "rev-list", "--all").decode().split()):
        head, sep, msg = data.decode(errors="replace").partition("\n\n")
        own = ("author ", "committer ")
        head = "\n".join(ln for ln in head.split("\n") if not ln.startswith(own))
        leaks.append(({"<commit-msg>"}, sha[:12], f"{head}{sep}{msg}"))
        hits |= {
            ("denylist", "<commit-msg>", sha[:12], r)
            for r in text_hits(f"{head}{sep}{msg}", rules)
        }
    refs = git(gd, "for-each-ref", "--format=%(objectname) %(refname)").decode(
        errors="replace"
    )
    for sha, _, ref in (line.partition(" ") for line in refs.splitlines()):
        hits |= {("denylist", "<ref>", sha[:12], r) for r in text_hits(ref, rules)}
    for sha, ref, name, email, _, msg in tag_objects(gd):
        leaks.append(({ref}, sha[:12], msg))
        hits |= {("denylist", ref, sha[:12], r) for r in text_hits(msg, rules)}
        hits |= {
            ("denylist", "<ident>", sha[:12], r)
            for r in text_hits(f"{name}\n{email}", rules)
        }
    return hits, leaks


def scan_dir(root, rules):
    """--dir (release assets): every file gets text rules + extraction, and all of its text feeds gitleaks."""
    if not os.path.isdir(root):
        raise sl.InputError(f"{root}: not a directory")
    hits, leaks = set(), []
    for d, dirs, files in os.walk(root):
        if any(os.path.islink(os.path.join(d, n)) for n in dirs + files):
            raise sl.InputError(
                f"{root}: symlink under --dir: refusing to follow or skip"
            )
        for f in files:
            p = os.path.relpath(os.path.join(d, f), root)
            with open(os.path.join(d, f), "rb") as fh:
                data = fh.read()
            step, rids, leak = scan_blob(data, rules)
            hits |= {(step, p, "-", r) for r in rids}
            hits |= {("denylist", p, "-", r) for r in text_hits(p, rules)}
            leaks.append(({p}, "-", leak))
    if not leaks:
        raise sl.InputError(f"{root}: no files: nothing to vouch for")
    return hits, leaks


def tag_objects(gd):
    """[(sha, ref|<tag>, tagger name, email, ts, tag name + message)] for every tag object under --all, nested too."""
    out = git(
        gd,
        "rev-list",
        "--all",
        "--objects",
        "--filter=object:type=tag",
        "--filter-provided-objects",
    )
    refs = {}
    for line in git(
        gd, "for-each-ref", "--format=%(objectname) %(refname)"
    ).splitlines():
        sha, _, ref = line.decode(errors="replace").partition(" ")
        refs.setdefault(sha, ref)
    rows = []
    for sha, data in read_blobs(
        gd, [ln.split()[0] for ln in out.decode(errors="replace").splitlines()]
    ):
        head, _, msg = data.decode(errors="replace").partition("\n\n")
        h = dict(ln.split(" ", 1) for ln in head.splitlines() if " " in ln)
        m = re.fullmatch(r"(.*) <(.*)> (\d+) [+-]\d{4}", h.get("tagger", ""))
        name, email, ts = m.groups() if m else ("", "", None)
        rows.append(
            (sha, refs.get(sha, "<tag>"), name, email, ts, f"{h.get('tag', '')}\n{msg}")
        )
    return rows


def require_history(gd):
    if (
        not git(gd, "for-each-ref").strip()
        or git(gd, "rev-list", "--all", "--count").strip() == b"0"
    ):
        raise sl.InputError("mirror has no refs or no commits: nothing to vouch for")
    if git(gd, "for-each-ref", "refs/replace/").strip() or os.path.exists(
        f"{gd}/info/grafts"
    ):
        raise sl.InputError(
            "mirror has refs/replace/* or info/grafts: history is altered"
        )


def policy_hits(gd):
    """Commits + tag objects the optional history-policy module flags as own policy hits."""
    own = subprocess.run(
        ["git", "config", "user.email"],
        capture_output=True,
        text=True,
        env=bare_env(gd),
    ).stdout.strip()
    if not own:
        raise sl.InputError("git config user.email unset: own identity unknown")
    r = subprocess.run(
        [sys.executable, "-I", str(sl.HISTORY_STEP), "history", "--all"],
        capture_output=True,
        text=True,
        env=bare_env(gd),
    )
    if r.returncode not in (0, 1) or not HISTORY_SUMMARY.search(r.stdout):
        raise sl.InputError(
            f"history-policy module failed: {(r.stderr or r.stdout).strip()[-400:]}"
        )
    hits = {
        (POLICY, "-", line[:12], "commit")
        for line in r.stdout.splitlines()
        if re.match(r"[0-9a-f]{12} ", line)
    }
    mod = sl.history_step()
    for sha, ref, _, email, ts, _ in tag_objects(gd):
        if ts and mod.flags(email, own, ts):
            hits.add((POLICY, ref, sha[:12], "tag"))
    return hits


def shown(path, rules):
    """A path/ref matching any text rule prints as its sha1 prefix (accept globs still see the real path)."""
    digest = hashlib.sha1(path.encode()).hexdigest()[:8]
    return f"<redacted:{digest}>" if text_hits(path, rules) else path


def accepted(hit, accepts):
    step, path, _, rule = hit
    return any(
        a["step"] == step and a["rule"] == rule and fnmatch.fnmatchcase(path, a["path"])
        for a in accepts
    )


def timed(label, fn, *a):
    t0 = time.monotonic()
    print(f"gate: [{t0 - T0:.0f}s] {label} start", file=sys.stderr, flush=True)
    out = fn(*a)
    t1 = time.monotonic()
    print(
        f"gate: [{t1 - T0:.0f}s] {label} done ({t1 - t0:.1f}s)",
        file=sys.stderr,
        flush=True,
    )
    return out


T0 = time.monotonic()


def main(argv=None):
    ap = argparse.ArgumentParser(description="pre-publish scan gate over a bare mirror")
    ap.add_argument("src", nargs="?")
    ap.add_argument(
        "--dir", help="scan a plain directory (release assets), no git steps"
    )
    ap.add_argument("--manifest")
    ap.add_argument("--denylist", default=os.environ.get("SANITIZE_DENYLIST"))
    ap.add_argument(
        "--gitleaks-config",
        default=os.environ.get("SANITIZE_GITLEAKS_CONFIG") or GITLEAKS_CFG,
    )
    ap.add_argument("--keep", action="store_true")
    args = ap.parse_args(argv)
    if (args.src is None) == (args.dir is None):
        raise sl.InputError("give exactly one of SRC or --dir PATH")
    denylist = sl.required_path(args.denylist, "--denylist", "SANITIZE_DENYLIST")
    cfg = os.path.abspath(args.gitleaks_config)
    if not os.path.isfile(cfg):
        raise sl.InputError(f"--gitleaks-config {cfg}: not a file")
    if missing := [t for t in TOOLS if not shutil.which(t)]:
        raise sl.InputError(f"missing tool(s): {', '.join(missing)}")
    accepts = sl.load_manifest(args.manifest)["accept"] if args.manifest else []
    rules = term_rules(sl.load_terms(denylist))
    tmp = tempfile.mkdtemp(prefix="sanitize-gate-")
    try:
        if args.dir:
            scanned, leaks = timed("dir scan", scan_dir, args.dir, rules)
            leaked = timed("gitleaks text", gitleaks_text_hits, leaks, tmp, cfg)
            extra = []
        else:
            mirror = timed("mirror", resolve, args.src, tmp)
            require_history(mirror)
            scanned, leaks = timed("history scan", scan_history, mirror, rules)
            leaked = timed("gitleaks history", gitleaks_hits, mirror, tmp, cfg) | timed(
                "gitleaks text", gitleaks_text_hits, leaks, tmp, cfg
            )
            policy = timed(POLICY, policy_hits, mirror) if sl.history_step() else None
            extra = [(POLICY, policy)]  # None: module not installed, step skipped
        steps = [
            ("gitleaks", leaked),
            *[(s, {h for h in scanned if h[0] == s}) for s in ("denylist", "office")],
            *extra,
        ]
    finally:
        if args.keep:
            print(f"gate: kept {tmp}")
        else:
            shutil.rmtree(tmp, ignore_errors=True)
    total = 0
    for step, hits in steps:
        if hits is None:
            print(f"{step}: not installed")
            continue
        live = sorted(h for h in hits if not accepted(h, accepts))
        for s, path, obj, rule in live:
            print(s, shown(path, rules), obj, rule)
        print(f"{step}: {len(live)} hit(s)")
        total += len(live)
    print("gate: PASS" if not total else f"gate: FAIL ({total})")
    return 1 if total else 0


def run(fn):
    try:
        return fn()
    except (sl.InputError, OSError) as e:
        print(f"gate: ERROR {e}", file=sys.stderr)
        return 2
    except Exception as e:  # any crash is a tool error (2), never a hit (1)
        print(f"gate: ERROR {type(e).__name__}: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(run(main))
