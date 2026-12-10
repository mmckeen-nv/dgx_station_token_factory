"""Install pending files only. An explicit later activation applies them while held."""
import argparse,json,hashlib,shutil,datetime
from pathlib import Path
R=Path(__file__).resolve().parents[1]

def apply(worker,target,kind,apply=False):
 rows={x['worker']:x for x in json.loads((R/'bindings.json').read_text())['workers']}
 if worker not in rows:raise ValueError('Excluded worker')
 target=Path(target).resolve();hold=target/'STOP'
 updates={}
 brief=(R/'bindings'/f'{worker}.md').read_text()
 if kind=='linux-vm':
  if worker not in ['ubuntu-%02d'%i for i in range(1,6)]:raise ValueError('Worker/platform mismatch')
  updates[target/'NEXT-DIRECTIVE.txt']=brief
  updates[target/'TASK.md']=(target/'TASK.md').read_text().split('\n## Interactive laboratory publication\n')[0]+'\n## Interactive laboratory publication\n'+brief
 elif kind=='sandbox':
  if not worker.startswith(('hermes-','opencode-','openclaw-')):raise ValueError('Worker/platform mismatch')
  f=target/'inputs/STANDING-BRIEF.md';updates[f]=f.read_text().split('\n## Interactive laboratory publication\n')[0]+'\n## Interactive laboratory publication\n'+brief
  updates[target/'inputs/LAB-BINDING.json']=json.dumps({**rows[worker],'enabled':True,'release_root':str(R)},indent=2)
  updates[target/'inputs/LAB-BRIEF.md']=brief
  updates[target/'workspace/lab-binding.json']=json.dumps(rows[worker],indent=2)
 elif kind=='windows-host':
  if not worker.startswith('windows-'):raise ValueError('Worker/platform mismatch')
  f=target/'operator-feedback.json';d=json.loads(f.read_text());d[worker]=brief;updates[f]=json.dumps(d,indent=2)
  scene=json.loads((R/'data'/f'{worker}.json').read_text())
  updates[target/'demo-inputs'/f'{worker}.json']=json.dumps({'lab':scene,'source_files':{p.name:p.read_text() for p in (R/'worker-kit').glob('*.py')},'campaigns':json.loads((R/'campaigns'/f'{worker}.json').read_text()) if (R/'campaigns'/f'{worker}.json').exists() else None,'engineering_charter':(R/'campaigns/ENGINEERING-CHARTER.md').read_text(),'staged':True},separators=(',',':'))
 plan={'worker':worker,'writes':[str(p) for p in updates],'starts_work':False,'requires_hold':True}
 if not apply:return plan
 campaign=R/'campaigns'/f'{worker}.json'
 if campaign.exists() and any(x['family']!='retrieval' for x in json.loads(campaign.read_text())['projects']):
  readiness=R/'approved/readiness'/f'{worker}.json'
  if not readiness.is_file():raise ValueError('Engineering worker toolchain/data readiness must be approved before binding activation')
  ready=json.loads(readiness.read_text())
  if ready.get('worker')!=worker or ready.get('ready') is not True or not ready.get('reviewer') or not ready.get('environment_fingerprint'):raise ValueError('Invalid host-owned readiness approval')
 if not hold.exists() or (target/'HUMAN_CONTROL').exists():raise ValueError('Explicit local STOP required; human hold must not be bypassed')
 for p in updates:
  if p.is_symlink() or not p.resolve().is_relative_to(target):raise ValueError('Unsafe target')
 backup=target/'.lab-binding-backups'/datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%f');backup.mkdir(parents=True)
 for p,text in updates.items():
  if p.exists():
   b=backup/p.relative_to(target);b.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(p,b)
  p.parent.mkdir(parents=True,exist_ok=True);temp=p.with_name(p.name+'.pending-lab');temp.write_text(text);temp.replace(p)
 kit=target/'workspace/lab-kit' if kind=='sandbox' else target/'lab-kit' if kind=='linux-vm' else None
 if kit:
  shutil.copytree(R/'worker-kit',kit,dirs_exist_ok=True)
  shutil.copy2(R/'data'/f'{worker}.json',kit/'scene-example.json')
  if (R/'campaigns'/f'{worker}.json').exists():shutil.copy2(R/'campaigns'/f'{worker}.json',kit/'campaigns.json')
  shutil.copy2(R/'campaigns/ENGINEERING-CHARTER.md',kit/'ENGINEERING-CHARTER.md')
  shutil.copy2(R/'campaigns/PHYSICS-READINESS.md',kit/'PHYSICS-READINESS.md')
  shutil.copy2(R/'campaigns/engineering-run.example.json',kit/'engineering-run.example.json')
 return {**plan,'state':'installed-while-stopped','hold_preserved':hold.exists()}
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--worker',required=True);p.add_argument('--target',type=Path,required=True);p.add_argument('--kind',choices=['sandbox','linux-vm','windows-host'],required=True);p.add_argument('--apply',action='store_true');a=p.parse_args();print(json.dumps(apply(a.worker,a.target,a.kind,a.apply)))
