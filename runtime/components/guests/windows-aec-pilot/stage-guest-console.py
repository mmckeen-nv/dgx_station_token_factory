"""Wire the Station's AEC preview and focused-window action to its guest console."""
from pathlib import Path
import shutil

root = Path('__DGX_SERVICE_ROOT__')
app = root / 'dev_host.py'
src = app.read_text()
entry = next(line for line in src.splitlines() if line.startswith('AEC_DESKTOP_VIEW='))
pilot = Path(__file__).resolve().parent
html = (pilot / 'aec-preview.html').read_text().replace('__PREVIEW_SCRIPT__', (pilot / 'desktop-preview.js').read_text())
src = src.replace(entry, 'AEC_DESKTOP_VIEW='+repr(html.encode()), 1)
# An unchanged desktop image is valid for two full capture periods plus jitter.
src = src.replace("os.fstat(stream.fileno()).st_mtime<5:raise OSError('stale')",
                  "os.fstat(stream.fileno()).st_mtime<25:raise OSError('stale')")
# The shared dashboard opens the native and project panes directly.
compile(src, str(app), 'exec')
for path, data in ((app,src),):
    if path.read_text()!=data:
        tmp = path.with_suffix('.guest-console-tmp')
        shutil.copy2(path,tmp)
        tmp.write_text(data)
        tmp.replace(path)
