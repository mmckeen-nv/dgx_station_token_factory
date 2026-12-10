"""Activate the guest pixel stream only after a verified live frame exists, in Station WSL."""
from pathlib import Path
import os,shutil,time
app=Path('__DGX_SERVICE_ROOT__/dev_host.py')
frame=Path('/mnt/c/tools/aec-pilot/live/desktop.jpg')
def ready():
    try:return 0<=time.time()-frame.stat().st_mtime<25 and frame.read_bytes()[:2]==bytes.fromhex('ffd8')
    except OSError:return False
if not ready():raise SystemExit('Live pilot desktop is unavailable; existing worker view was preserved.')
s=app.read_text()
anchor='  local_states=read('
if '__DGX_AEC_VM__ physical desktop' not in s:
    if s.count(anchor)!=1:raise RuntimeError('Unknown Windows constellation adapter')
    code='''  # __DGX_AEC_VM__ physical desktop captured in the worker's interactive guest.
  if p=='/result-preview.html' and urllib.parse.parse_qs(u.query).get('agent')==['ubuntu-01']:
   return self.send(AEC_DESKTOP_VIEW, mime='text/html; charset=utf-8')
  if p=='/api/aec-guest-frame':
   frame=Path('/mnt/c/tools/aec-pilot/live/desktop.jpg')
   try:
    with frame.open('rb') as stream:
     if not 0<=time.time()-os.fstat(stream.fileno()).st_mtime<25:raise OSError('stale')
     raw=stream.read(16*1024*1024+1)
    if len(raw)>16*1024*1024 or raw[:2]!=bytes.fromhex('ffd8') or raw[-2:]!=bytes.fromhex('ffd9'):raise ValueError()
   except (OSError,ValueError):return self.send({'error':'Live guest desktop unavailable'},503)
   return self.send(raw,mime='image/jpeg')
'''
    pilot=Path(__file__).resolve().parent
    html=(pilot/'aec-preview.html').read_text().replace('__PREVIEW_SCRIPT__',(pilot/'desktop-preview.js').read_text())
    s=s.replace(anchor,code+anchor)
    s=s.replace('class Handler(BaseHTTPRequestHandler):','import os\nAEC_DESKTOP_VIEW='+repr(html.encode())+'\nclass Handler(BaseHTTPRequestHandler):',1)
    if 'AEC_DESKTOP_VIEW=' not in s:raise RuntimeError('Unknown handler')
    compile(s,str(app),'exec')
    tmp=app.with_suffix('.aec-tmp')
    shutil.copy2(app,tmp);tmp.write_text(s);tmp.replace(app)
