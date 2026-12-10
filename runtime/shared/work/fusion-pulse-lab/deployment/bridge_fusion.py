"""Mirror a verified, published Ubuntu-05 presentation into one bounded static directory."""
import hashlib
import json
import os
import re
import resource
import subprocess
import sys
import tempfile
from pathlib import Path

here=Path(__file__).resolve().parent
sys.path.insert(0,str(here.parent/'presentation'))
from render_live import publish
BASE=Path.home()/'work'
ACCESS=BASE/'gallery-refine-20261028'
OUT=BASE/'sphere-dashboard/public/fusion-live'
LIMIT=32*1024**2
TTL=4

def sha(data):
    return hashlib.sha256(data).hexdigest()

def store(path,data):
    temp=None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
            temp=Path(f.name);f.write(data);f.flush();os.fchmod(f.fileno(),0o644)
        os.replace(temp,path)
    finally:
        if temp: temp.unlink(missing_ok=True)

def accept(header,page):
    digest=sha(page)
    if header.get('size')!=len(page) or len(page)>LIMIT or digest!=header.get('page_sha256'):
        raise ValueError('Presentation transport mismatch')
    marker=b'<script id="record" type="application/json">'
    _,sep,tail=page.partition(marker)
    raw,closing,_=tail.partition(b'</script>')
    if not sep or not closing:raise ValueError('No embedded pair')
    pair=json.loads(raw)
    data=json.dumps(pair,separators=(',',':'),allow_nan=False).encode()
    if sha(data)!=header.get('pair_sha256') or pair.get('worker')!='ubuntu-05' or pair.get('status')!='published':
        raise ValueError('Pair does not match publication')
    if not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}-[0-9a-f]{12}',pair.get('pair_id','')):
        raise ValueError('Invalid pair identity')
    # The dashboard origin serves only exact output of the operator-owned local template.
    with tempfile.TemporaryDirectory() as tmp:
        source=Path(tmp)/'pair.json';source.write_bytes(data)
        trusted=publish(source,Path(tmp)/'page.html').read_bytes()
    if trusted!=page:raise ValueError('Rendered presentation differs from trusted release')
    OUT.mkdir(parents=True,exist_ok=True)
    path=OUT/(digest+'.html')
    if not path.exists() or sha(path.read_bytes())!=digest:store(path,trusted)
    index=dict(schema='fusion-page/v1',worker='ubuntu-05',pair_id=pair['pair_id'],turn=pair['turn'],
               published_utc=pair['published_utc'],page_sha256=digest,pair_sha256=sha(data),
               entrypoint='/fusion-live/'+path.name)
    encoded=(json.dumps(index)+'\n').encode()
    mode={'burn':'burn','confinement':'field','wall_design':'wall'}.get(pair.get('experiment'),'heat')
    if pair.get('experiment')=='reactor':
        b,c=(pair['exhaust'][name]['design'] for name in ('baseline','candidate'))
        mode='reactor' if any(b[k]!=c[k] for k in ('major_m','minor_m','field_T','current_MA')) else 'divertor'
    store(OUT/(mode+'.json'),encoded)
    store(OUT/'latest.json',encoded)
    pinned=set()
    for name in ('heat','field','wall','reactor','divertor','burn'):
        pointer=OUT/(name+'.json')
        if pointer.is_file():pinned.add(json.loads(pointer.read_text())['page_sha256']+'.html')
    pages=sorted((p for p in OUT.iterdir() if p!=path and re.fullmatch('[a-f0-9]{64}\\.html',p.name)),
                 key=lambda p:p.stat().st_mtime_ns,reverse=True)
    for old in pages[TTL-1:]:
        if old.name not in pinned:old.unlink()

def main():
    if any((BASE/system/flag).exists() for system in ('autonomous-fleet-20261027','ubuntu-vms-20261028') for flag in ('STOP','DRAIN')):
        return
    known=''
    try:
        pointer=json.loads((OUT/'latest.json').read_bytes())
        key=pointer['page_sha256']
        if re.fullmatch('[a-f0-9]{64}',key) and (OUT/(key+'.html')).is_file():known=key
    except (OSError,TypeError,KeyError,ValueError):pass
    cmd=['ssh','-T','-o','BatchMode=yes','-o','IdentitiesOnly=yes','-o','StrictHostKeyChecking=yes',
         '-o','UserKnownHostsFile='+str(ACCESS/'station2-known-hosts'),'-o','ConnectTimeout=5',
         '-i',str(ACCESS/'vm-evidence-readonly'),'__DGX_CORE_USER_AT____DGX_PEER_HOST__','export']
    with tempfile.TemporaryFile() as out:
        cap=LIMIT+2048
        subprocess.run(cmd,input=json.dumps({'kind':'fusion-page/v1','if_sha256':known}).encode(),
                       stdout=out,stderr=subprocess.DEVNULL,timeout=18,check=True,
                       preexec_fn=lambda:resource.setrlimit(resource.RLIMIT_FSIZE,(cap,cap)))
        out.seek(0);header=json.loads(out.readline(2048))
        if header.get('status') in ('held','unchanged'):return
        if header.get('status')!='published':raise ValueError('Unexpected export status')
        accept(header,out.read(LIMIT+1))

if __name__=='__main__':main()
