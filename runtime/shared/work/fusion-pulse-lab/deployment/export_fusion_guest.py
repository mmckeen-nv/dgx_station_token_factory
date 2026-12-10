"""Station-supplied read-only Ubuntu-05 export. The caller provides only a known digest."""
import hashlib
import json
import re
import socket
import sys
from pathlib import Path

root=Path.home()/'workloads'
if socket.gethostname().split('.')[0]!='swarm-ubuntu-05':
    raise SystemExit('Wrong guest')
if any((root/flag).exists() for flag in ('STOP','DRAIN','HUMAN_CONTROL')):
    print('{"status":"held"}')
    raise SystemExit
def bounded(rel,limit):
    p=root/rel
    if p.resolve()!=p or not p.is_file() or p.stat().st_size>limit:
        raise ValueError("Unsafe publication")
    with p.open('rb') as stream:data=stream.read(limit+1)
    if len(data)>limit:raise ValueError("Oversized publication")
    return data

mark=bounded('fusion-pulse-lab/publication.json',2048)
digest=json.loads(mark)
for key in ('pair_sha256','renderer_sha256','page_sha256'):
    if not re.fullmatch('[0-9a-f]{64}',digest[key]):raise ValueError('Invalid digest')
if digest['page_sha256']==sys.argv[1]:
    print('{"status":"unchanged"}')
else:
    page=bounded('evidence/fusion-current/index.html',8*1024**2)
    if hashlib.sha256(page).hexdigest()!=digest['page_sha256'] or mark!=bounded('fusion-pulse-lab/publication.json',2048):
        raise ValueError("Incomplete publication")
    header=json.dumps(dict(status='published',size=len(page),**{k:digest[k] for k in ('page_sha256','pair_sha256','renderer_sha256')})).encode()
    sys.stdout.buffer.write(header+b'\n'+page)
