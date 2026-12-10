"""Worker-side completion marker. Run only after a real milestone and local checks."""
import argparse,hashlib,json,datetime
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('--worker',required=True);p.add_argument('--run-id',required=True);p.add_argument('--kind',required=True);p.add_argument('--data',type=Path,required=True);p.add_argument('--root',type=Path,required=True);p.add_argument('--source',action='append',required=True);p.add_argument('--milestone',required=True);a=p.parse_args();root=a.root.resolve();sources=[]
if a.worker=='ubuntu-06' or a.worker.startswith('rt-'):raise SystemExit('Security excluded')
for rel in a.source:
 q=root/rel
 if Path(rel).is_absolute() or '..' in Path(rel).parts or q.is_symlink() or not q.resolve().is_relative_to(root) or not q.is_file():raise SystemExit('Source must be a real file inside the result directory')
 sources.append(dict(path=rel,sha256=hashlib.sha256(q.read_bytes()).hexdigest()))
d=json.loads(a.data.read_text());result=dict(schema_version=1,worker=a.worker,run_id=a.run_id,kind=a.kind,data=d,complete=True,observed_at=datetime.datetime.now(datetime.timezone.utc).isoformat(),sources=sources,milestone={'name':a.milestone,'state':'agent-reported'},limitations=d.get('limitations',['See source report; publication does not grant domain acceptance.']))
tmp=root/'lab-result.pending';tmp.write_text(json.dumps(result,allow_nan=False,separators=(',',':')));tmp.replace(root/'lab-result.json');print('Publication marker written; host verification still required.')
