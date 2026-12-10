"""Refresh all already-pinned Fusion views after a template release."""
from pathlib import Path
import hashlib
import json
import tempfile
from bridge_fusion import OUT, store
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'presentation'))
from render_live import publish

def refresh(mode):
    pointer=OUT/(mode+'.json')
    if not pointer.exists():return
    original=pointer.read_bytes()
    meta=json.loads(original)
    html=(OUT/(meta['page_sha256']+'.html')).read_bytes()
    if hashlib.sha256(html).hexdigest()!=meta['page_sha256']:raise ValueError('Page digest mismatch')
    pair=json.loads(html.split(b'<script id="record" type="application/json">',1)[1].split(b'</script>',1)[0])
    raw=json.dumps(pair,separators=(',',':'),allow_nan=False).encode()
    if hashlib.sha256(raw).hexdigest()!=meta['pair_sha256']:raise ValueError('Pair digest mismatch')
    with tempfile.TemporaryDirectory() as temp:
        source=Path(temp)/'pair.json';source.write_bytes(raw)
        page=publish(source,Path(temp)/'page.html').read_bytes()
    digest=hashlib.sha256(page).hexdigest()
    if meta['page_sha256']==digest or pointer.read_bytes()!=original:return
    store(OUT/(digest+'.html'),page)
    meta.update(page_sha256=digest,entrypoint='/fusion-live/'+digest+'.html')
    store(pointer,(json.dumps(meta)+'\n').encode())

if __name__=='__main__':
    for mode in ('heat','field','wall','reactor','divertor'):refresh(mode)
