"""Open the installed Hermes Chat tab at the session owned by this guest's supervisor."""
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
from urllib.parse import urlencode

from fastapi.responses import HTMLResponse, RedirectResponse
from hermes_cli import web_server
from hermes_cli.main import main

home = Path.home()


@web_server.app.middleware('http')
async def local_chat_frame(request, call_next):
    response = await call_next(request)
    if request.url.path.rstrip('/') in ('/chat', '/__enter'):
        policy = response.headers.get('Content-Security-Policy', '')
        directives = [s for s in policy.split(';') if s.strip() and not s.strip().lower().startswith('frame-ancestors ')]
        directives.append("frame-ancestors 'self' http://localhost:3110 http://__DGX_LOOPBACK__:3110")
        response.headers['Content-Security-Policy'] = '; '.join(directives)
    return response


@web_server.app.get('/__enter', include_in_schema=False)
def enter():
    try:
        status = json.loads((home / 'workloads/status.json').read_text())
        sid = status.get('session')
        # Keep the completed session visible only during this turn's handoff.
        # The next status file selects its own session, never the DB's last row.
        import time
        live = status.get('running') and Path('/proc', str(int(status['pid']))).is_dir()
        end = time.time() if live else float(status.get('finished_at') or 0)
        between = (status.get('running') is False and status.get('returncode') == 0
                   and 0 <= time.time() - end <= 125)
        if (live or between) and not (home / 'workloads/STOP').exists() and not status.get('paused'):
            if between:
                sid = None
            uri = 'file:' + str(home / '.hermes-vm/state.db') + '?mode=ro'
            with sqlite3.connect(uri, uri=True, timeout=2) as db:
                row = db.execute("""SELECT id FROM sessions WHERE source='tool'
                                 AND started_at BETWEEN ? AND ? ORDER BY started_at DESC LIMIT 1""",
                                 (status['started_at'] - 2, end + 2)).fetchone()
                if row:
                    sid = row[0]
                if sid and not db.execute('SELECT 1 FROM sessions WHERE id=?', (sid,)).fetchone():
                    sid = None
            if sid and re.fullmatch(r'[\w-]{8,96}', sid):
                return RedirectResponse('/chat?' + urlencode({'resume': sid}), 307,
                                        headers={'Cache-Control': 'no-store'})
    except (KeyError, TypeError, ValueError, OSError, sqlite3.Error):
        pass
    return HTMLResponse(
        '<!doctype html><html lang="en"><meta charset="utf-8"><meta http-equiv="refresh" content="3">'
        '<meta name="color-scheme" content="dark"><title>Between runs</title><style>body{margin:0;background:#0c151f;color:#dbe9f7;display:grid;place-items:center;height:100dvh;font:15px system-ui}</style><body><p>Connecting to the next Hermes session…</p></body></html>',
        503, headers={'Cache-Control': 'no-store', 'Retry-After': '3'},
    )


# Register the worker redirect ahead of the upstream catch-all SPA route.
web_server.app.router.routes.insert(0, web_server.app.router.routes.pop())

if __name__ == '__main__':
    os.environ.setdefault('HERMES_SKIP_NODE_BOOTSTRAP', '1')
    sys.argv = ['hermes', 'dashboard', '--host', '__DGX_LOOPBACK__', '--port', '9119', '--no-open', '--skip-build']
    main()
