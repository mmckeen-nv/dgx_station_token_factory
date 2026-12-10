"""Private noVNC console for __DGX_AEC_VM__, reachable through Station SSH."""
import argparse
import asyncio
import json
import os
from pathlib import Path
import secrets
import sys
import time

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "console-lib"))
from tornado import httpserver, web, websocket

GUEST = ("__DGX_AEC_ADDRESS__", 5900)
ANCESTORS = " ".join(f"http://{host}:{port}" for host in ("__DGX_LOOPBACK__", "localhost") for port in (23110, 3110))


class LocalRequest:
    def prepare(self):
        if self.request.host not in self.settings["hosts"]:
            raise web.HTTPError(403)

    def set_default_headers(self):
        self.set_header("Cache-Control", "no-store")
        self.set_header("Referrer-Policy", "no-referrer")
        self.set_header("X-Content-Type-Options", "nosniff")
        if self.request.path == "/interact":
            self.set_header("Content-Security-Policy", "frame-ancestors http://localhost:23110 http://__DGX_LOOPBACK__:23110")
        elif self.request.path == "/watch":
            self.set_header("Content-Security-Policy", f"frame-ancestors {ANCESTORS}")
        else:
            self.set_header("X-Frame-Options", "DENY")


class Page(LocalRequest, web.RequestHandler):
    def get(self):
        mode = "watch" if self.request.path == "/watch" else "operator"
        html = (ROOT / "vnc-console.html").read_text(encoding="utf-8")
        self.set_header("Content-Type", "text/html; charset=utf-8")
        self.finish(html.replace("__PREVIEW_SCRIPT__", (ROOT / "desktop-preview.js").read_text(encoding="utf-8")).replace("__PAGE_KEY__", self.settings["keys"][mode]).replace("__PAGE_MODE__", mode))


class Snapshot(LocalRequest, web.RequestHandler):
    def get(self):
        try:
            with (ROOT / "live" / "desktop.jpg").open("rb") as source:
                if not 0 <= time.time() - os.fstat(source.fileno()).st_mtime < 25:
                    raise OSError("Stale guest preview")
                data = source.read(16 * 1024 * 1024 + 1)
            if len(data) > 16 * 1024 * 1024 or not data.startswith(b"\xff\xd8") or not data.endswith(b"\xff\xd9"):
                raise OSError("Incomplete guest preview")
        except OSError:
            raise web.HTTPError(503)
        self.set_header("Content-Type", "image/jpeg")
        self.finish(data)


class Assets(LocalRequest, web.StaticFileHandler):
    pass


class Session(LocalRequest, web.RequestHandler):
    def post(self):
        state = self.settings
        if self.request.headers.get("Origin") != "http://" + self.request.host:
            raise web.HTTPError(403)
        if self.request.headers.get("Content-Type", "").split(";")[0] != "application/json":
            raise web.HTTPError(415)
        try:
            mode = json.loads(self.request.body)["mode"]
        except (ValueError, KeyError, TypeError):
            raise web.HTTPError(400)
        supplied = self.request.headers.get("X-AEC-Console", "")
        if mode != "control":
            raise web.HTTPError(400)
        if not secrets.compare_digest(supplied, state["keys"]["operator"]):
            raise web.HTTPError(403)
        if mode == "control" and state["owner"][0] is not None:
            raise web.HTTPError(409)
        try:
            password = (ROOT / "private" / ("vnc-" + mode)).read_text(encoding="utf-8-sig").strip()
        except OSError:
            raise web.HTTPError(503)
        if not password:
            raise web.HTTPError(503)
        tickets = state["tickets"]
        for token, (_, expires) in list(tickets.items()):
            if expires <= time.monotonic():
                del tickets[token]
        if len(tickets) >= 128:
            raise web.HTTPError(429)
        token = secrets.token_urlsafe(24)
        tickets[token] = (mode, time.monotonic() + 10)
        self.finish({"ticket": token, "password": password})


class Bridge(LocalRequest, websocket.WebSocketHandler):
    """Each ticket opens exactly one connection to this guest's RFB service."""
    writer = None
    pump = None

    def check_origin(self, origin):
        return origin == "http://" + self.request.host

    def select_subprotocol(self, protocols):
        return "binary" if "binary" in protocols else None

    async def open(self, token):
        entry = self.settings["tickets"].pop(token, None)
        if not entry or entry[1] <= time.monotonic() or not self.check_origin(self.request.headers.get("Origin", "")):
            self.close(1008, "Session expired")
            return
        if entry[0] == "control":
            if self.settings["owner"][0] is not None:
                self.close(1008, "Another tab has control")
                return
            self.settings["owner"][0] = self
        self.set_nodelay(True)
        try:
            reader, self.writer = await asyncio.wait_for(asyncio.open_connection(*GUEST), 4)
            if self.ws_connection is None:
                self.writer.close()
                return
            self.pump = asyncio.create_task(self.relay(reader))
        except (OSError, TimeoutError):
            self.close(1011, "Guest VNC unavailable")

    async def relay(self, reader):
        try:
            while data := await reader.read(65536):
                await self.write_message(data, binary=True)
        except (OSError, websocket.WebSocketClosedError):
            pass
        finally:
            self.close()

    async def on_message(self, message):
        if not isinstance(message, bytes) or not self.writer:
            self.close(1003)
            return
        try:
            self.writer.write(message)
            await self.writer.drain()
        except OSError:
            self.close()

    def on_close(self):
        if self.settings["owner"][0] is self:
            self.settings["owner"][0] = None
        if self.writer:
            self.writer.close()
        if self.pump:
            self.pump.cancel()


async def serve(port):
    app = web.Application([
        (r"/(?:watch|interact)?", Page), (r"/snapshot.jpg", Snapshot), (r"/session", Session),
        (r"/rfb/([A-Za-z0-9_-]+)", Bridge),
        (r"/novnc/(.*)", Assets, {"path": str(ROOT / "novnc")}),
    ], hosts={f"{host}:{port}" for host in ("__DGX_LOOPBACK__", "localhost")},
       keys={mode: secrets.token_urlsafe(32) for mode in ("operator", "watch")},
       tickets={}, owner=[None], websocket_max_message_size=2**20,
       websocket_ping_interval=15, websocket_ping_timeout=10,
       log_function=lambda handler: None)
    httpserver.HTTPServer(app, max_body_size=8192).listen(port, address="__DGX_LOOPBACK__")
    await asyncio.Event().wait()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=39109)
    parser.add_argument("--guest-address", default=GUEST[0])
    args = parser.parse_args()
    GUEST = (args.guest_address, 5900)
    asyncio.run(serve(args.port))
