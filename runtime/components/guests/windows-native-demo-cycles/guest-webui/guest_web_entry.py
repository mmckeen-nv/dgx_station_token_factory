"""Run the worker's installed Hermes dashboard with a current-session launch URL."""
import json
import os
from pathlib import Path
import re
import sqlite3
import site
from urllib.parse import urlencode

# The installer's Windows shim may execute scripts using the underlying CPython.
# Add the same installed environment used by its native CLI, including its .pth files.
if os.environ.get("HERMES_WEB_SITE"):
    site.addsitedir(os.environ["HERMES_WEB_SITE"])

from fastapi.responses import HTMLResponse, RedirectResponse
from hermes_cli import web_server

STATE = Path("C:/Swarm/state")
HERMES_HOME = Path(os.environ["HERMES_HOME"])


@web_server.app.middleware("http")
async def operator_frame(request, call_next):
    response = await call_next(request)
    if request.url.path.rstrip("/") in ("/__enter", "/chat"):
        policy = response.headers.get("Content-Security-Policy", "")
        parts = [directive for directive in policy.split(";") if directive.strip()
                 and not directive.strip().lower().startswith("frame-ancestors ")]
        parts.append("frame-ancestors 'self' http://localhost:3110 http://__DGX_LOOPBACK__:3110")
        response.headers["Content-Security-Policy"] = "; ".join(parts)
    return response


@web_server.app.get("/__enter", include_in_schema=False)
def enter():
    try:
        state = json.loads((STATE / "worker.json").read_text(encoding="utf-8-sig"))
        if state.get("running"):
            uri = (HERMES_HOME / "state.db").as_uri() + "?mode=ro"
            with sqlite3.connect(uri, uri=True, timeout=2) as database:
                row = database.execute("""
                    SELECT id FROM sessions WHERE source='oneshot' AND started_at >= ?
                    ORDER BY started_at ASC LIMIT 1
                """, (float(state["at"])-8,)).fetchone()
            if row and re.fullmatch(r"[\w-]{8,96}", row[0]):
                return RedirectResponse("/chat?" + urlencode({"resume":row[0]}), 307,
                                        headers={"Cache-Control":"no-store"})
    except (OSError, TypeError, ValueError, KeyError, sqlite3.Error):
        pass
    return HTMLResponse('<!doctype html><meta charset=utf-8><meta http-equiv=refresh content=3>'
                        '<meta name="color-scheme" content="dark"><title>Between runs</title><style>body{margin:0;background:#0c151f;color:#dbe9f7;display:grid;place-items:center;height:100dvh;font:15px system-ui}</style><p>Connecting to the next Hermes session…</p>',
                        status_code=503, headers={"Cache-Control":"no-store","Retry-After":"3"})


web_server.app.router.routes.insert(0, web_server.app.router.routes.pop())
if __name__ == "__main__":
    web_server.start_server(host="__DGX_LOOPBACK__", port=9119, open_browser=False, isolated=True)
