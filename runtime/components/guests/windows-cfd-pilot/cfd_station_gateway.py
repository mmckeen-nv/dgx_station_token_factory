"""Bind a new CFD worker identity using the Station's existing Switchyard broker implementation."""
import os
import json
import sys
import threading
import tempfile
import time
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, '__DGX_OPT_ROOT__')
import model_broker as station
from cfd_guest_gateway import Handler, SOCKET


class CfdHandler(Handler):
    def do_POST(self):
        if self.path != '/v1/lab-observation':
            return super().do_POST()
        if not self.permitted():
            return
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if not 0 < size <= 192 * 1024:
                return self.reply(413, {'error': 'Invalid observation size'})
            observation = json.loads(self.rfile.read(size))
            if not isinstance(observation, dict) or observation.get('worker') != 'cfd-01':
                return self.reply(400, {'error': 'Expected CFD guest observation'})
            apps = observation['apps']
            if not all(isinstance(apps[k], bool) for k in ('desktop','solving','paraview')):
                return self.reply(400, {'error': 'Expected process status'})
            if apps.get('fieldCount') not in (0, 1, 2):
                return self.reply(400, {'error': 'Invalid view count'})
            live = {k: apps[k] for k in ('desktop','solving','paraview','fieldCount')}
            live['at'] = int(time.time())
            for dst, record in ((Path('/run/tokenfactory-cfd/observation.json'), observation),
                                (Path('/mnt/c/tools/cfd-pilot/live/worker.json'), live)):
                with tempfile.NamedTemporaryFile('w', dir=dst.parent, delete=False) as f:
                    json.dump(record, f, separators=(',', ':'))
                try:
                    os.replace(f.name, dst)
                finally:
                    Path(f.name).unlink(missing_ok=True)
            return self.reply(200, {'received': live['at']})
        except (KeyError, TypeError, ValueError):
            return self.reply(400, {'error': 'Invalid observation'})

def main():
    for model in station.MODELS:
        threading.Thread(target=station.dispatch, args=(model,), daemon=True).start()
    path = Path(SOCKET)
    path.unlink(missing_ok=True)
    with station.Server(str(path), station.Handler) as server:
        os.chmod(path, 0o600)
        server.worker = 'cfd-01'
        threading.Thread(target=server.serve_forever, daemon=True).start()
        with ThreadingHTTPServer(('__DGX_LOOPBACK__', int(os.environ['GUEST_BROKER_PORT'])), CfdHandler) as guest:
            try:
                guest.serve_forever()
            finally:
                server.shutdown()

if __name__ == '__main__':
    main()
