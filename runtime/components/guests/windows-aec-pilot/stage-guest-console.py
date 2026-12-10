"""Wire the Station's AEC preview and focused-window action to its guest console."""
from pathlib import Path
import shutil

root = Path('__DGX_SERVICE_ROOT__')
app = root / 'dev_host.py'
js = root / 'source/snapshot/work/sphere-dashboard/public/sphere.js'
url = 'http://localhost:39109/'
src = app.read_text()
entry = next(line for line in src.splitlines() if line.startswith('AEC_DESKTOP_VIEW='))
pilot = Path(__file__).resolve().parent
html = (pilot / 'aec-preview.html').read_text().replace('__PREVIEW_SCRIPT__', (pilot / 'desktop-preview.js').read_text())
src = src.replace(entry, 'AEC_DESKTOP_VIEW='+repr(html.encode()), 1)
# An unchanged desktop image is valid for two full capture periods plus jitter.
src = src.replace("os.fstat(stream.fileno()).st_mtime<5:raise OSError('stale')",
                  "os.fstat(stream.fileno()).st_mtime<25:raise OSError('stale')")
code = js.read_text()
anchor = 'function toggleAgentWebUI(id){'
marker = "if(id==='ubuntu-01'){location.assign('"+url+"');return;}"
if marker not in code:
    if code.count(anchor) != 1:
        raise RuntimeError('Unknown constellation action')
    code = code.replace(anchor, anchor+marker, 1)
compile(src, str(app), 'exec')
for path, data in ((js,code),(app,src)):
    if path.read_text()!=data:
        tmp = path.with_suffix('.guest-console-tmp')
        shutil.copy2(path,tmp)
        tmp.write_text(data)
        tmp.replace(path)
