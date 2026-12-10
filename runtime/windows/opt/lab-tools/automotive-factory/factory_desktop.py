"""Read-only adapter between the native factory display and Windows-01's gauge feed."""
import json
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

class DisallowRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None

opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), DisallowRedirect())
lock = threading.Lock()
last_fetched = last_saved = retry_dedicated_at = 0
snapshot = None

def read_snapshot(state):
    global snapshot, last_fetched, last_saved, retry_dedicated_at
    with lock:
        now = time.monotonic()
        cache = state/'factory-floor-snapshot.json'
        if now-last_fetched>0.8 or snapshot is None:
            last_fetched = now
            try:
                cfg = json.loads((state/'instance.json').read_text(encoding='utf-8-sig'))
                if cfg['id'] != 'windows-01':
                    raise ValueError('Worker identity mismatch')
                def fetch(path):
                    req=urllib.request.Request(cfg['endpoint'].rstrip('/')+path,
                                               headers={'Authorization':'Bearer '+cfg['token']})
                    with opener.open(req,timeout=3) as response:
                        return json.loads(response.read(8_000_000))
                candidate=None
                if now>=retry_dedicated_at:
                    try:candidate=fetch('/api/factory-view')
                    except urllib.error.HTTPError as error:
                        if error.code!=404:raise
                        retry_dedicated_at=now+30
                if candidate is None:
                    candidate=fetch('/api/lab-input').get('factory_desktop_snapshot')
                if not (isinstance(candidate,dict) and 'desktop_snapshot_at' in candidate):
                    raise ValueError('Snapshot unavailable')
                snapshot=candidate
                if now-last_saved>30:
                    tmp=cache.with_suffix('.next');tmp.write_text(json.dumps(snapshot));tmp.replace(cache)
                    last_saved=now
            except (KeyError,ValueError,OSError,urllib.error.URLError):
                if snapshot is None:
                    snapshot=json.loads(cache.read_text())
        return snapshot
