"""Planted-hit fixture repo for the sanitation gate + runner tests (every value invented)."""

import datetime
import hashlib
import io
import os
import subprocess
import zipfile
from pathlib import Path

# fixed UTC+02:00, the offset every fixture commit is stamped with
TZ = datetime.timezone(datetime.timedelta(hours=2))
TERM = Path(__file__).with_name("fixture-terms.txt").read_text().split()[0]
KEY = hashlib.md5(b"sanitize-fixture").hexdigest()
HOME_PATH = "/" + "home" + "/fixtureuser/data/out.csv"
# emails assembled at runtime so no literal address sits in the source
OWN, ALIAS, UP = (
    "@".join(("me", "fixture.test")),
    "@".join(("4242+fixture-handle", "users.noreply.github.com")),
    "@".join(("up", "example.com")),
)
# the one commit time every fixture commit gets unless build(stamps=...) overrides it
AT = int(datetime.datetime(2026, 11, 8, tzinfo=TZ).timestamp())


class _Repo:
    def __init__(self, path):
        self.path = path
        path.mkdir(parents=True)
        self.git("init", "-q", "-b", "main")

    def git(self, *a, who=OWN, at=AT, input=None):
        env = {
            **os.environ,
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
            **{
                f"GIT_{r}_{k}": v
                for r in ("AUTHOR", "COMMITTER")
                for k, v in (
                    ("NAME", who.split("@")[0]),
                    ("EMAIL", who),
                    ("DATE", f"@{at} +0200"),
                )
            },
        }
        env.pop("GIT_DIR", None)
        return subprocess.run(
            ["git", "-C", str(self.path), *a],
            env=env,
            input=input,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()

    def commit(self, msg, at, who=OWN, files=(), rm=()):
        for name, text in dict(files).items():
            (self.path / name).write_bytes(
                text if isinstance(text, bytes) else text.encode()
            )
            self.git("add", name)
        for name in rm:
            self.git("rm", "-q", name)
        self.git("commit", "-q", "--allow-empty", "-m", msg, who=who, at=at)
        return self.git("rev-parse", "HEAD")


def xlsx(text):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("xl/sharedStrings.xml", f"<sst><si><t>{text}</t></si></sst>")
    return buf.getvalue()


def build(d, clean=False, alias=None, stamps=None):
    """Build the fixture under d; returns its file:// URL. clean=True: same DAG, no planted hit.

    alias: the second own-looking identity on `feature` (default ALIAS); stamps: {slot: unix time}."""
    alias = alias or ALIAS
    r = _Repo(Path(d) / "src")
    at = (stamps or {}).get
    term = "" if clean else f" {TERM}"
    r.commit(f"init{term}", at("init", AT), files={"notes.md": f"notes{term}\n"})
    key = "None" if clean else f'"{KEY}"'
    c2 = r.commit("config", at("config", AT), files={"config.py": f"api_key = {key}\n"})
    r.git("tag", "-a", "v0.1", "-m", "v0.1", c2, at=at("v0.1", AT))
    r.commit(
        "move notes",
        at("move notes", AT),
        files={
            "paths.txt": "data/out.csv\n" if clean else HOME_PATH + "\n",
            "data.xlsx": xlsx(f"report{term}"),
        },
        rm=["notes.md"],
    )
    r.git("switch", "-q", "-c", "feature", "main~2")
    r.commit(
        "feature",
        at("feature", AT),
        who=OWN if clean else alias,
        files={"feature.txt": "f\n"},
    )
    r.git("switch", "-q", "-c", "upstream", "main~2")
    r.commit("upstream base", at("upstream base", AT), files={"upstream.txt": "u\n"})
    r.commit(
        "upstream change",
        at("upstream change", AT),
        who=UP,
        files={"upstream.txt": "u2\n"},
    )
    r.git("switch", "-q", "-c", "feature2", "main~1")
    r.commit("feature2", at("feature2", AT), files={"feature2.txt": "f2\n"})
    r.git("switch", "-q", "main")
    r.git(
        "merge",
        "-q",
        "--no-ff",
        "-m",
        "merge feature",
        "feature",
        at=at("merge feature", AT),
    )
    r.commit("after merge", at("after merge", AT), files={"after.txt": "a\n"})
    # side branch, not main: main^2 must stay `feature`
    r.git("switch", "-q", "-c", "rename" if clean else f"rename-{TERM}")
    r.git("mv", "data.xlsx", "data.bak")
    r.commit(
        "rename", at("rename", AT), files={f"{'name' if clean else TERM}.txt": "n\n"}
    )
    r.git("switch", "-q", "main")
    return f"file://{r.path}"
