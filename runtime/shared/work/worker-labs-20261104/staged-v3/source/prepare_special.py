"""Complete multi-asset publication marker for the existing Spaceflight/Isaac viewer."""
import argparse,json,hashlib
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('--worker',required=True,choices=['ubuntu-02','ubuntu-04']);p.add_argument('--run-id',required=True);p.add_argument('--snapshot',type=Path,required=True);a=p.parse_args();root=a.snapshot.resolve();files=[]
for f in sorted(root.rglob('*')):
 if f.name.startswith('lab-publication.'):continue
 if f.is_symlink():raise SystemExit('Symlink in snapshot')
 if f.is_file():files.append(dict(path=str(f.relative_to(root)),sha256=hashlib.sha256(f.read_bytes()).hexdigest()))
tmp=root/'lab-publication.pending';tmp.write_text(json.dumps(dict(worker=a.worker,run_id=a.run_id,complete=True,sources=files)));tmp.replace(root/'lab-publication.json');print('Complete multi-asset marker saved; host verification required')
