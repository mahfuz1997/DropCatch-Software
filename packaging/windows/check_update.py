"""Build check: the last published version updates itself to this build, as it will on your PC.

    python check_update.py            needs dist/DropCatch-<version>-windows-portable.zip, made by build.py

The published program runs with its own data, asks "GitHub" for the newest version, downloads this build, checks and
installs it and starts it. This build isn't published yet, so a small server here plays GitHub. Every other site is
refused: the program gets out through this server only.
"""
import hashlib
import http.cookiejar
import http.server
import json
import os
import re
import shutil
import socketserver
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import zipfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from dropcatch import __version__  # noqa: E402
from dropcatch.updates import DOWNLOADS, version_of  # noqa: E402

REPO = "mahfuz1997/DropCatch-Software"
HOME = "http://127.0.0.1:3000"
WHO = {"username": "admin", "password": "correct horse"}


# -------------------------------------------------------------------- the last published version
def fetch(url: str, tries: int = 4) -> bytes:
    head = {"User-Agent": "DropCatch build"}
    if url.startswith("https://api.github.com/") and os.environ.get("GH_TOKEN"):
        head["Authorization"] = f"Bearer {os.environ['GH_TOKEN']}"
    for n in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=head), timeout=120) as r:
                return r.read()
        except OSError as e:
            if n == tries - 1:
                raise
            print(f"{url}: {e}, once more")
            time.sleep(2 ** n * 3)


def last_published(before: str) -> tuple[str, bytes] | None:
    """(version, its portable zip) of the newest release older than this one."""
    found = []
    for r in json.loads(fetch(f"https://api.github.com/repos/{REPO}/releases?per_page=30")):
        v = r["tag_name"].lstrip("v")
        a = next((a for a in r["assets"] if a["name"] == f"DropCatch-{v}-windows-portable.zip"), None)
        if a and not r["draft"] and not r["prerelease"] and version_of(v) and version_of(v) < version_of(before):
            found.append((version_of(v), v, a))
    if not found:
        return None
    _, v, a = max(found, key=lambda x: x[0])
    data = fetch(a["browser_download_url"])
    if a.get("digest") and a["digest"] != "sha256:" + hashlib.sha256(data).hexdigest():
        raise SystemExit(f"the published {v} came down damaged")
    return v, data


# -------------------------------------------------------------------- GitHub, as far as the update needs it
class GitHub(socketserver.ThreadingTCPServer):
    allow_reuse_address = daemon_threads = True

    def __init__(self, version: str, pack: Path, work: Path):
        import trustme
        ca = trustme.CA()  # made for this run and thrown away with it
        ca.cert_pem.write_to_path(str(work / "ca.pem"))
        self.tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ca.issue_cert("github.com", "api.github.com").configure_cert(self.tls)
        self.pack, url = pack, f"{DOWNLOADS}v{version}/DropCatch-{version}-windows-portable.zip"
        self.release = {"tag_name": f"v{version}", "html_url": f"https://github.com/{REPO}/releases/tag/v{version}", "body": "What's new", "assets": [
            {"name": url.rsplit("/", 1)[1], "size": pack.stat().st_size, "state": "uploaded", "browser_download_url": url,
             "digest": "sha256:" + hashlib.sha256(pack.read_bytes()).hexdigest()}]}
        self.given, self.refused = Counter(), Counter()
        super().__init__(("127.0.0.1", 0), Way)
        threading.Thread(target=self.serve_forever, daemon=True).start()

    def handle_error(self, request, client_address):
        pass  # a connection the program closed


class Way(socketserver.StreamRequestHandler):
    """The way out of the program: CONNECT to a site."""

    def handle(self):
        to = self.rfile.readline().decode("latin-1").split()
        while self.rfile.readline().strip():
            pass
        host = to[1].split("/")[2] if len(to) > 1 and "//" in to[1] else to[1].split(":")[0] if len(to) > 1 else "?"
        if to[:1] != ["CONNECT"] or host not in ("github.com", "api.github.com"):
            self.server.refused[host] += 1
            self.wfile.write(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
            return
        self.wfile.write(b"HTTP/1.1 200 Connection established\r\n\r\n")
        Site(self.server.tls.wrap_socket(self.connection, server_side=True), self.client_address, self.server)


class Site(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_GET(self):
        s = self.server
        s.given[self.path] += 1
        if self.path == f"/repos/{REPO}/releases/latest":
            data, kind = json.dumps(s.release).encode(), "application/json"
        elif self.path == s.release["assets"][0]["browser_download_url"].removeprefix("https://github.com"):
            data, kind = s.pack.read_bytes(), "application/octet-stream"
        else:
            return self.send_error(404)
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):
        pass


# -------------------------------------------------------------------- the running program
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))


def ask(method: str, path: str, body: dict | None = None, timeout: float = 30):
    req = urllib.request.Request(HOME + path, json.dumps(body).encode() if body is not None else None, method=method,
                                 headers={"Content-Type": "application/json", "X-Requested-With": "dropcatch"})
    with OPENER.open(req, timeout=timeout) as r:
        return json.loads(r.read())


def state() -> dict | None:
    try:
        return ask("GET", "/api/auth/state", timeout=2)
    except (OSError, ValueError):
        return None


def wait(what: str, seconds: float, look):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if got := look():
            return got
        time.sleep(0.1)
    raise SystemExit(f"waited {seconds:.0f} seconds in vain: {what}")


def close_all(where: Path) -> None:
    """Only the copies that run from this check's own folder."""
    if os.name == "nt":
        subprocess.run(["powershell", "-NoProfile", "-Command", f"Get-Process DropCatch -ErrorAction SilentlyContinue | "
                        f"Where-Object {{ $_.Path -like '{where}\\*' }} | Stop-Process -Force"], check=False)


# -------------------------------------------------------------------- the check
def main() -> None:
    work = Path(tempfile.mkdtemp(prefix="dropcatch-check-")).resolve()  # the full path: Windows gives a short one
    pack = ROOT / "dist" / f"DropCatch-{__version__}-windows-portable.zip"
    last = last_published(__version__)
    old, data, new = (*last, __version__) if last else (__version__, pack.read_bytes(), "99.0")  # nothing published: from itself to itself
    print(f"{old} updates itself to this build of {__version__}")
    (work / "old.zip").write_bytes(data)
    with zipfile.ZipFile(work / "old.zip") as z:
        z.extractall(work / "installed")
    app, home = work / "installed" / "DropCatch", work / "appdata" / "DropCatch"
    (app / "portable.txt").unlink()  # like an installed copy: its data is in %APPDATA%
    (app / "sales").mkdir()
    (app / "sales" / "mine.csv").write_text("keep me")
    (app / "_internal" / "old.txt").write_text("goes with the old version")
    github = GitHub(new, pack, work)
    try:
        run(work, app, home, github, old)
    finally:
        close_all(work)
        for f in ("dropcatch.log", "update.log"):
            text = (home / f).read_text(encoding="utf-8", errors="replace") if (home / f).exists() else ""
            print(f"--- the end of {f}", *text.splitlines()[-25:], sep="\n")
        print("sites refused:", dict(github.refused.most_common(12)))
    shutil.rmtree(work, ignore_errors=True)


def run(work: Path, app: Path, home: Path, github: GitHub, old: str) -> None:
    env = {**os.environ, "APPDATA": str(work / "appdata"), "HTTPS_PROXY": f"http://127.0.0.1:{github.server_address[1]}",
           "HTTP_PROXY": f"http://127.0.0.1:{github.server_address[1]}", "NO_PROXY": "127.0.0.1,localhost", "SSL_CERT_FILE": str(work / "ca.pem")}
    p = subprocess.Popen([str(app / "DropCatch.exe"), "--background"], env=env)
    first = wait("the published version starts", 90, state)
    if first["version"] != old or not first["setup_needed"]:
        raise SystemExit(f"another copy answers: {first}")
    ask("POST", "/api/auth/setup", WHO)
    ask("PUT", "/api/accounts/dynadot", {"config": {"api_key": "made-up-key"}, "enabled": False})
    ask("POST", "/api/portfolio", {"domains": "mine.com mine2.net", "cost": 12.5})
    ask("PUT", "/api/settings", {"quiet": {"enabled": True, "from": 1, "to": 6}, "updates": {"check": False, "auto": False}})
    wait("the window is there", 60, lambda: not ask("GET", "/api/updates")["blocked"] or None)  # the server answers a little before it
    found = ask("POST", "/api/updates/check", {})
    if not found["ready"] or found["blocked"]:
        raise SystemExit(f"no update offered: {found}")
    ask("POST", "/api/updates/install", {})
    last = time.monotonic()  # when the published version last answered

    def gone() -> bool:
        nonlocal last
        if p.poll() is not None:
            return True
        try:
            if (error := ask("GET", "/api/updates", timeout=5)["error"]):
                raise SystemExit(f"the published version could not install it: {error}")
            if p.poll() is None:  # else the new one may have answered
                last = time.monotonic()
        except OSError:
            pass
        return False
    wait("the published version closes", 300, gone)
    now = wait("the new version answers", 200, state)
    away = time.monotonic() - last
    if now["version"] != __version__ or now["setup_needed"]:
        raise SystemExit(f"after the update: {now}")
    ask("POST", "/api/auth/login", WHO)
    result = wait("the result of the update", 200, lambda: ask("GET", "/api/updates").get("result"))
    wait("the helper cleans up", 60, lambda: not [f for f in app.iterdir() if re.search(r"\.(old|new)$", f.name)])
    accounts, names = ask("GET", "/api/accounts"), json.dumps(ask("GET", "/api/portfolio"))
    quiet = ask("GET", "/api/settings")["quiet"]
    checks = {
        "it says so": result["ok"] and result["from"] == old,
        "the account": any(a["registrar"] == "dynadot" and not a["enabled"] for a in accounts),
        "the portfolio": "mine.com" in names and "mine2.net" in names,
        "the settings": quiet == {"enabled": True, "from": 1, "to": 6},
        "your sales files": (app / "sales" / "mine.csv").read_text() == "keep me",
        "a backup from before": bool(list((home / "backups").glob(f"dropcatch-{old}-before-*.db"))),
        "nothing left of the old program": not (app / "_internal" / "old.txt").exists(),
        "data stays in its place": not (app / "portable.txt").exists() and not (app / "data").exists(),
        "the log goes on": f"DropCatch {__version__} starting" in (home / "dropcatch.log").read_text(encoding="utf-8", errors="replace"),
        "a score from the new version": 0 < score() <= 100,
    }
    for what, ok in checks.items():
        print("ok  " if ok else "FAIL", what)
    print(f"away for {away:.1f} seconds; the download was asked for {sum(n for k, n in github.given.items() if k.endswith('.zip'))} time(s)")
    if not all(checks.values()):
        raise SystemExit("the update did not keep everything")


def score() -> float:
    try:
        return float(ask("GET", "/api/score/domain/carinsurance.com", timeout=120)["score"])
    except (urllib.error.HTTPError, KeyError, TypeError) as e:
        print("score:", e)
        return 0


if __name__ == "__main__":
    main()
