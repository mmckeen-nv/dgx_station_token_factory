"""Read-only verification of a staged manifest; no activation or workload execution."""
import argparse,json,hashlib
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('release',type=Path);a=p.parse_args();r=a.release.resolve();m=json.loads((r/'MANIFEST.json').read_text())
for f in m['files']:
 q=r/f['path']
 if Path(f['path']).is_absolute() or '..' in Path(f['path']).parts or q.is_symlink() or not q.resolve().is_relative_to(r):raise SystemExit('Unsafe manifest path')
 if q.stat().st_size!=f['bytes'] or hashlib.sha256(q.read_bytes()).hexdigest()!=f['sha256']:raise SystemExit('Manifest mismatch: '+f['path'])
print(json.dumps({'verified_files':len(m['files']),'state':m['state'],'activated':(r/'ACTIVATED').exists()}))
