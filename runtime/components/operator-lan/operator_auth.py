"""Local Caddy authorization service. Run in the gateway's private directory."""
import argparse
import getpass
import hashlib
import hmac
import html
import ipaddress
import os
import re
import secrets
import sqlite3
import sys
import threading
import time
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

COOKIE = "__Host-TFOperator"
PREFIX = "/__operator/"
LIFETIME = 400 * 86400  # Browser persistence cap. Renew on dashboard visits.
DB = "operator.sqlite3"
KDF = 600000
login_lock = threading.Lock()


def connect():
    return sqlite3.connect(DB, timeout=5)


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def derive(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt, KDF)


def configure(password):
    if len(password) < 16 or len(password.encode()) > 512:
        raise ValueError("Use at least 16 characters and at most 512 bytes")
    salt = secrets.token_bytes(32)
    with closing(connect()) as db, db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS credential (id INTEGER PRIMARY KEY, salt BLOB, verifier BLOB);
        CREATE TABLE IF NOT EXISTS sessions (id TEXT PRIMARY KEY, created INTEGER);
        CREATE TABLE IF NOT EXISTS attempts (ip TEXT, stamp INTEGER);
        """)
        db.execute("REPLACE INTO credential VALUES(1,?,?)", (salt, derive(password, salt)))
        db.execute("DELETE FROM sessions")
        db.execute("DELETE FROM attempts")


def login(ip, password):
    with login_lock, closing(connect()) as db, db:
        now = int(time.time())
        db.execute("DELETE FROM attempts WHERE stamp <= ?", (now - 60,))
        total, local = db.execute("SELECT count(*),count(*) FILTER(WHERE ip=?) FROM attempts", (ip,)).fetchone()
        if total >= 48 or local >= 6:
            return 429, None
        salt, verifier = db.execute("SELECT salt,verifier FROM credential WHERE id=1").fetchone()
        if not hmac.compare_digest(derive(password, salt), verifier):
            db.execute("INSERT INTO attempts VALUES(?,?)", (ip, now))
            return 401, None
        token = secrets.token_urlsafe(32)
        db.execute("INSERT INTO sessions VALUES(?,?)", (digest(token), now))
        db.execute("DELETE FROM attempts WHERE ip=?", (ip,))
        return 303, token


GRAFANA = "/grafana/d/windows-swarm/windows-station-swarm-telemetry"

def destination(uri):
    # Never redirect to a supplied host or path. Preserve only the selected worker.
    query = parse_qs(urlsplit(uri).query)
    if uri.partition("?")[0] == GRAFANA or query.get("grafana") == ["1"]:
        return "/?grafana=1"
    worker = query.get("interact", [""])[0]
    return "/?interact=" + worker if re.fullmatch("[a-z0-9-]{1,60}", worker) else "/"


def page(name, target, message="", code=""):
    prompt = f'<p role="alert">{html.escape(message)}</p>' if message else ""
    pairing = f'<details open><summary>Browser ID for local approval</summary><code>{code}</code></details>' if code else ""
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Token Factory · Sign in</title>
<style>*{{box-sizing:border-box}}body{{margin:0;background:#060f1a;color:#edf5ff;font:16px system-ui;display:grid;place-items:center;min-height:100dvh}}
main{{width:min(92vw,420px);background:#101f2f;padding:32px;border:1px solid #2e465b;border-radius:18px}}
b{{color:#b7f65b;font-size:13px;letter-spacing:.1em}}h1{{font-size:26px;margin:12px 0 24px}}
input,button{{width:100%;padding:13px;border-radius:7px;font:inherit;margin-top:8px}}
input{{background:#06121f;color:white;border:1px solid #60758a}}button{{border:0;background:#a8eb45;cursor:pointer;font-weight:650;margin:18px 0}}
small,details{{color:#b0c3d6;line-height:1.5}}details{{margin-top:1em;overflow-wrap:anywhere}}p{{color:#ffb79a}}</style>
<main><b>TOKEN FACTORY</b><h1>{html.escape(name)}</h1>{prompt}
<form method="post" action="{PREFIX}login{target[1:]}">
<label>Operator password<input name="password" type="password" autocomplete="current-password" required autofocus></label>
<button>Sign in</button></form><small>No idle timeout. Sign out on shared devices.</small>{pairing}</main></html>"""


class AuthServer(ThreadingHTTPServer):
    # A cold page requests the dashboard scripts and many work previews at once.
    request_queue_size = 128


class Handler(BaseHTTPRequestHandler):
    timeout = 30
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass  # No credentials or request URLs in logs.

    def send(self, status, body="", redirect=None, token=None):
        data = body.encode()
        self.send_response(status)
        self.send_header("Cache-Control", "private, no-store")
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
        self.send_header("Referrer-Policy", "same-origin")
        if redirect:
            self.send_header("Location", redirect)
        if token is not None:
            self.send_header("Set-Cookie", f"{COOKIE}={token}; Path=/; Max-Age={LIFETIME if token else 0}; Secure; HttpOnly; SameSite=Lax")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def token(self):
        matches = re.findall(r"(?:^|;\s*)" + COOKIE + r"=([A-Za-z0-9_-]{43})(?:;|$)", self.headers.get("Cookie", ""))
        return matches[0] if len(matches) == 1 else ""


    def publication(self, session):
        # Sandbox subrequests have an opaque origin and no operator cookie.
        # One capability covers exactly one immutable render bundle and GET/HEAD.
        # Only the main viewer listener calls this variant of forward_auth.
        if self.headers.get("X-Forwarded-Method") not in ("GET", "HEAD"):
            return False
        uri = self.headers.get("X-Forwarded-Uri", "")
        match = re.fullmatch(r"/api/lab-view/([a-f0-9]{64})/(?:_scope/([a-f0-9]{64})/)?([^?#]+)", uri.partition("?")[0])
        if not match:
            return False
        bundle, proof, asset = match.groups()
        if any(p in ("", ".", "..") for p in asset.split("/")) or re.search(r"(?i)%2e|%2f|%5c|%25|\\", asset):
            self.send(400, "Invalid publication path.")
            return True

        def capability(key):
            return hmac.new(key.encode(), b"view-v1/" + bundle.encode(), hashlib.sha256).hexdigest()

        if proof:
            with closing(connect()) as db:
                allowed = any(hmac.compare_digest(proof, capability(key)) for key, in db.execute("SELECT id FROM sessions"))
            self.send(204 if allowed else 401)
            return True
        if not session or not asset.lower().endswith(".html"):
            return False
        target = "/api/lab-view/" + bundle + "/_scope/" + capability(session) + "/" + asset
        if "?" in uri:
            target += "?" + uri.partition("?")[2]
        self.send(307, redirect=target)
        return True

    def do_GET(self):
        path = self.path.partition("?")[0]
        token = self.token()
        with closing(connect()) as db:
            active = token and db.execute("SELECT 1 FROM sessions WHERE id=?", (digest(token),)).fetchone()
        if path == "/verify-publication" and self.publication(digest(token) if active else None):
            return
        if path in ("/verify", "/verify-publication"):
            if active:
                return self.send(204)
            uri = self.headers.get("X-Forwarded-Uri", "")
            if self.headers.get("X-Forwarded-Method") == "GET" and uri.partition("?")[0] in ("/", GRAFANA):
                return self.send(303, redirect=PREFIX + "login" + destination(uri)[1:])
            return self.send(401, "Operator sign-in required.")
        if path == PREFIX + "session":
            return self.send(204, token=token) if active else self.send(401)
        if path == PREFIX + "login":
            target = destination(self.path)
            if active:
                return self.send(303, redirect=GRAFANA if target == "/?grafana=1" else target, token=token)
            # Optional first-device pairing. Only the local administrator can
            # approve the public fingerprint. The bearer never enters a URL.
            if self.path == PREFIX + "login?pair=1":
                new = secrets.token_urlsafe(32)
                return self.send(200, page(self.server.name, target, code=digest(new)), token=new)
            return self.send(200, page(self.server.name, target))
        self.send(404)

    def do_POST(self):
        self.close_connection = True
        if self.headers.get("Origin") != self.server.origin:
            return self.send(403)
        path = self.path.partition("?")[0]
        if path == PREFIX + "logout":
            with closing(connect()) as db, db:
                db.execute("DELETE FROM sessions WHERE id=?", (digest(self.token()),))
            return self.send(303, redirect=PREFIX + "login", token="")
        if path != PREFIX + "login":
            return self.send(404)
        length = self.headers.get("Content-Length", "")
        if not length.isdecimal() or len(length) > 4 or int(length) > 2048 or self.headers.get_content_type() != "application/x-www-form-urlencoded":
            return self.send(400)
        data = self.rfile.read(int(length)).decode("utf-8", "replace")
        pwd = parse_qs(data).get("password", [""])[0]
        status, token = login(self.headers.get("X-Operator-IP", "local"), pwd)
        target = destination(self.path)
        if token:
            return self.send(303, redirect=GRAFANA if target == "/?grafana=1" else target, token=token)
        message = "Too many attempts. Try again in a minute." if status == 429 else "Incorrect operator password."
        self.send(status, page(self.server.name, target, message))


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    cmds = parser.add_subparsers(dest="action", required=True)
    cmds.add_parser("password")
    cmds.add_parser("revoke-all")
    for cmd in ("approve", "revoke"):
        cmds.add_parser(cmd).add_argument("fingerprint")
    run = cmds.add_parser("serve")
    run.add_argument("platform", choices=["linux", "windows"])
    run.add_argument("address", type=ipaddress.IPv4Address)
    run.add_argument("--port", type=int, default=24400)
    args = parser.parse_args()
    if args.action == "password":
        configure(getpass.getpass("New operator password: ") if sys.stdin.isatty() else sys.stdin.readline().rstrip("\r\n"))
    elif args.action == "serve":
        with closing(connect()) as db:
            if not db.execute("SELECT 1 FROM credential WHERE id=1").fetchone():
                parser.error("Set a password first")
        server = AuthServer(("127.0.0.1", 24399), Handler)
        server.origin = f"https://{args.address}:{args.port}"
        server.name = "Dual DGX Station · Linux" if args.platform == "linux" else "DGX Station · Windows"
        server.serve_forever()
    else:
        with closing(connect()) as db, db:
            if args.action == "revoke-all":
                db.execute("DELETE FROM sessions")
            elif not re.fullmatch("[0-9a-f]{64}", args.fingerprint):
                parser.error("Expected a browser fingerprint")
            elif args.action == "approve":
                db.execute("INSERT INTO sessions VALUES(?,?)", (args.fingerprint, int(time.time())))
            else:
                db.execute("DELETE FROM sessions WHERE id=?", (args.fingerprint,))
