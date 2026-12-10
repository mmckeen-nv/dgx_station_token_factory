"""A loopback installation of the constellation project viewer and artifact catalog."""
import argparse
import fcntl
import hashlib
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from artifact_service import Catalog
from commission import commission, write_json

HERE = Path(__file__).resolve().parent
WORKER = 'opencode-01'
TASK = 'job-900001'
VIEW = '/result-preview.html?agent=' + WORKER + '&interactive=1'


def serve(root, platform):
    receipt = json.loads((root/'receipt.json').read_text())
    catalog = Catalog(root/'fleet', root/'catalog')
    artifacts = catalog.artifacts(WORKER, TASK)
    report = next(a for a in artifacts if a['latest'] and a['path'] == 'index.html')
    if report['sha256'] != receipt['artifact_sha256']:
        raise ValueError('Publication differs from the commissioning receipt')
    item = dict(kind='html', task=TASK, url=report['preview_url'], saved_at=report['saved_at'],
                revision=report['sha256'], file_count=1)
    row = dict(id=WORKER, current_task=TASK, revision=report['sha256'], preview=item,
               direct_output=item, publication_state='current', preview_is_current_task=True, file_count=1)
    assets = {'/result-preview.html': ('result-preview.html', 'text/html'),
              '/result-preview.css': ('result-preview.css', 'text/css'),
              '/result-preview.js': (platform+'.js', 'text/javascript')}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            path = urllib.parse.urlsplit(self.path).path
            if path == '/':
                self.send_response(302)
                self.send_header('Location', VIEW)
                self.end_headers()
                return
            if path in assets:
                name, kind = assets[path]
                data = (HERE/'viewer'/name).read_bytes()
            elif path in (report['download_url'], report['preview_url']):
                obj, _, _, _ = catalog.asset(report['id'])
                data, kind = obj.read_bytes(), 'text/html'
            elif path in ('/api/output-status','/commissioning.json','/api/work/'+WORKER+'/'+TASK):
                body = {'/api/output-status': {'agents':[row]}, '/commissioning.json': receipt,
                        '/api/work/'+WORKER+'/'+TASK: {'agent_id':WORKER,'task_id':TASK,'artifacts':artifacts}}[path]
                data, kind = json.dumps(body).encode(), 'application/json'
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header('Content-Type',kind+'; charset=utf-8')
            self.send_header('Content-Length',str(len(data)))
            self.send_header('Cache-Control','no-store')
            if path in (report['download_url'], report['preview_url']):
                self.send_header('Content-Security-Policy', "sandbox; default-src 'none'; style-src 'unsafe-inline'")
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(('localhost', 0), Handler) as server:
        write_json(root/'listener.json', {'pid':os.getpid(),'port':server.server_port})
        server.serve_forever()


def check_view(root):
    receipt = json.loads((root/'receipt.json').read_text())
    listener = json.loads((root/'listener.json').read_text())
    url = f"http://localhost:{listener['port']}"
    def get(path):
        with urllib.request.urlopen(url+path,timeout=5) as response:
            return response.read()
    if json.loads(get('/commissioning.json')) != receipt:
        raise RuntimeError('Listener ownership check failed')
    if b'result-preview.js' not in get(VIEW):
        raise RuntimeError('Project viewer did not load')
    row, = json.loads(get('/api/output-status'))['agents']
    record, = json.loads(get('/api/work/'+WORKER+'/'+TASK))['artifacts']
    if row['preview']['url'] != record['preview_url']:
        raise RuntimeError('Viewer selected a different artifact')
    for route in (record['preview_url'],record['download_url']):
        if hashlib.sha256(get(route)).hexdigest() != receipt['artifact_sha256']:
            raise RuntimeError('Published bytes failed verification')
    return {'scope':'isolated project viewer','url':url+VIEW,'root':str(root),**receipt}


def start_view(root, platform):
    if (root/'listener.json').exists():
        try:
            return check_view(root)
        except (ConnectionError, urllib.error.URLError):
            (root/'listener.json').unlink()
    with (root/'viewer.log').open('ab') as log:
        proc = subprocess.Popen([sys.executable,__file__,'--serve',str(root),platform],
                                start_new_session=True,stdin=subprocess.DEVNULL,stdout=log,stderr=log)
    for _ in range(100):
        if (root/'listener.json').exists():
            return check_view(root)
        if proc.poll() is not None:
            break
        time.sleep(.1)
    raise RuntimeError('Project viewer failed to start; see viewer.log')


def install(config, platform):
    if platform not in ('windows','linux'):
        raise ValueError('Unknown platform')
    base = Path(config['root']).expanduser().resolve()
    if base.exists() and not (base/'.commission-owner').is_file():
        raise ValueError('Select a new rehearsal root outside existing deployments')
    base.mkdir(parents=True,exist_ok=True,mode=0o700)
    with (base/'.commission-owner').open('a+') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        lock.seek(0)
        identity = json.dumps([platform,config['model'],config['endpoint'],config['opencode']])
        owner = lock.read()
        if owner and owner != identity:
            raise ValueError('This root belongs to another profile')
        if not owner:
            lock.write(identity)
            lock.flush()
        root = base/'installation'
        root.mkdir(exist_ok=True)
        if not (root/'receipt.json').exists():
            output, result = commission(base,config['opencode'],config['endpoint'],config['model'])
            fleet = root/'fleet'
            pub = fleet/'workers'/WORKER/'workspace'/'deliverables'/TASK
            pub.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(output,pub/'index.html')
            write_json(fleet/'roster.json',{'workers':[{'id':WORKER,'title':'Deployment commissioning'}]})
            (fleet/'events.jsonl').touch()
            catalog = Catalog(fleet,root/'catalog')
            catalog.scan()
            catalog.db.close()
            write_json(root/'receipt.json',dict(platform=platform,**result))
        return start_view(root,platform)


if __name__ == '__main__':
    if len(sys.argv)==4 and sys.argv[1]=='--serve':
        serve(Path(sys.argv[2]),sys.argv[3])
