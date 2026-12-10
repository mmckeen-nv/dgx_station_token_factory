"""Patch an existing native viewer without replacing unrelated installed changes."""
from pathlib import Path
import sys
root=Path(sys.argv[1])
def patch(path,before,after):
    s=path.read_text(encoding='utf-8-sig')
    if after in s:return
    if s.count(before)!=1:raise ValueError('Expected one anchor: '+str(path)+' '+before)
    s=s.replace(before,after)
    if path.suffix=='.py':compile(s,str(path),'exec')
    tmp=path.with_suffix('.factory-next');tmp.write_text(s,encoding='utf-8');tmp.replace(path)
p=root/'windows_viewer.py'
marker="            if parsed.path=='/health':"
patch(p,marker,"""            if store.work.name=='windows-01' and parsed.path=='/factory-floor':
                return self.send(200,Path(__file__).with_name('factory-floor.html').read_bytes(),'text/html')
            if store.work.name=='windows-01' and parsed.path=='/api/factory-live':
                from factory_desktop import read_snapshot
                try:return self.send(200,read_snapshot(store.state))
                except (OSError,ValueError):return self.send(503,{'error':'Waiting for first factory snapshot'})
"""+marker)
p=root/'viewer.html'
marker='async function followLatest(force=false){if(!latest)return;'
patch(p,marker,marker+"""if(latest.name==='Factory Planning'){
  const f=$('frame');current='Factory production floor';$('dashboard').classList.add('active');
  $('code').hidden=$('mesh').hidden=$('mesh-note').hidden=true;f.hidden=false;
  if(f.getAttribute('src')!=='/factory-floor'||f.hasAttribute('srcdoc')){f.removeAttribute('srcdoc');f.src='/factory-floor'}
  $('revision').textContent='Factory production floor';return;}""")
marker="const d=$('frame').contentDocument;const style="
patch(p,marker,"const d=$('frame').contentDocument;if(d.location.pathname==='/factory-floor')return;const style=")
