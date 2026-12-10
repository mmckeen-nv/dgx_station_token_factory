"""Add the CFD guest to the Windows constellation after seeing its actual desktop."""
from pathlib import Path
import os
import sys
import time

root = Path('__DGX_SERVICE_ROOT__')
pilot = Path('/mnt/c/tools/cfd-pilot')
frame = pilot/'live/desktop.jpg'
if not frame.is_file() or not 0 <= time.time()-frame.stat().st_mtime < 25:
    sys.exit('Waiting for an actual CFD guest desktop frame')
with frame.open('rb') as f:
    if f.read(2) != b'\xff\xd8': sys.exit('Invalid guest frame')
app = root/'dev_host.py'
js = root/'source/snapshot/work/sphere-dashboard/public/sphere.js'
html = (pilot/'cfd-preview.html').read_text().replace('__PREVIEW_SCRIPT__',(pilot/'desktop-preview.js').read_text())
s = app.read_text()
if 'CFD_DESKTOP_VIEW=' not in s:
    anchor = "  # __DGX_AEC_VM__ physical desktop"
    if s.count(anchor)!=1: raise RuntimeError('Unknown desktop adapter')
    start = s.index("  if p=='/api/aec-guest-frame':")
    end = s.index('  local_states=',start)
    frame_handler=s[start:end].replace('aec-guest-frame','cfd-guest-frame').replace('aec-pilot','cfd-pilot')
    s=s.replace('class Handler(BaseHTTPRequestHandler):','CFD_DESKTOP_VIEW='+repr(html.encode())+'\nclass Handler(BaseHTTPRequestHandler):',1)
    s=s.replace(anchor,"  if p=='/result-preview.html' and urllib.parse.parse_qs(u.query).get('agent')==['cfd-01']:\n   return self.send(CFD_DESKTOP_VIEW,mime='text/html; charset=utf-8')\n"+frame_handler+anchor)
    anchor="   return self.send({'agents':["
    if s.count(anchor)!=1: raise RuntimeError('Unknown fleet adapter')
    s=s.replace(anchor,"""   cfd_frame=Path('/mnt/c/tools/cfd-pilot/live/desktop.jpg')
   try:cfd_live=0<=time.time()-cfd_frame.stat().st_mtime<25
   except OSError:cfd_live=False
   cfd_active='cfd-01' in active_workers
   roster=roster+[{'id':'cfd-01','title':'Airfoil CFD Lab','task':'NACA 0012 external aerodynamics'}]
   states['cfd-01']={'runtime':'hermes','status':('unavailable' if not cfd_live else 'working' if cfd_active else 'ready'),'summary':('Desktop unavailable' if not cfd_live else 'Hermes inference active' if cfd_active else 'Windows guest desktop available')}
"""+anchor).replace("'hyperv' if w['id']=='ubuntu-01'","'hyperv' if w['id'] in ('ubuntu-01','cfd-01')")
old_line = next(line for line in s.splitlines() if line.startswith("   states['cfd-01']="))
if "cfd_observed" not in s:
    s=s.replace(old_line,"""   cfd_observed=read(Path('/mnt/c/tools/cfd-pilot/live/worker.json'),{})
   fresh=0<=time.time()-cfd_observed.get('at',0)<45
   apps=[]
   if fresh and cfd_observed.get('desktop'):apps.append('Hermes Desktop')
   if fresh and cfd_observed.get('solving'):apps.append('SU2 solving on CPU')
   if fresh and cfd_observed.get('paraview'):
    apps.append('ParaView · two pressure fields' if cfd_observed.get('fieldCount')==2 else 'ParaView open')
   states['cfd-01']={'runtime':'hermes','status':'unavailable' if not cfd_live else 'working' if cfd_active or (fresh and cfd_observed.get('solving')) else 'ready','summary':' · '.join(apps) or ('Windows guest desktop available' if cfd_live else 'Desktop unavailable')}""")
j=js.read_text()
# Current constellations own project and interaction navigation. On older
# builds, send the tile to the continuously refreshed, same-origin guest view.
if 'function showWorkerOutput(' not in j:
    anchor='function toggleAgentWebUI(id){'
    old="if(id==='cfd-01'){location.assign('http://localhost:39119/');return;}"
    hook="if(id==='cfd-01'){location.assign('/result-preview.html?agent=cfd-01');return;}"
    if old in j:
        j=j.replace(old,hook)
    elif hook not in j:
        if j.count(anchor)!=1:raise RuntimeError('Unknown worker window')
        j=j.replace(anchor,anchor+hook)
compile(s,str(app),'exec')
for p,contents in ((js,j),(app,s)):
    if p.read_text()!=contents:
        tmp=p.with_suffix('.cfd-new')
        tmp.write_text(contents)
        os.chmod(tmp,p.stat().st_mode)
        os.replace(tmp,p)
