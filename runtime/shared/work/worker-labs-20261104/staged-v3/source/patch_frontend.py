"""Reproduce reviewed overlays from exact reference files. No live writes."""
import subprocess,tempfile,shutil,json,hashlib
from pathlib import Path
R=Path(__file__).resolve().parents[1]
base=json.loads((R/'integration/baseline-sha256.json').read_text())
with tempfile.TemporaryDirectory() as td:
 for name,digest in base.items():
  p=R/'host-reference'/name
  if hashlib.sha256(p.read_bytes()).hexdigest()!=digest:raise ValueError('Reference changed')
  shutil.copy2(p,Path(td)/name)
 subprocess.run(['patch','-p0','-d',td,'-i',str(R/'integration/reviewed-overlay.patch')],check=True)
 for name in base:shutil.copy2(Path(td)/name,R/'integration'/name)
print('Reproduced reviewed overlay; no live writes')
