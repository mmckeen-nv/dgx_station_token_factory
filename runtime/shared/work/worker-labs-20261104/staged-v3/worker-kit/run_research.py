"""Worker-invoked bounded CPU experiment, never a background/activation entry point."""
import argparse,json,shutil,subprocess,sys,datetime
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('--worker',required=True);p.add_argument('--run-id',required=True);p.add_argument('--kind',choices=['radio','logistics'],required=True);p.add_argument('--seed',type=int,required=True);p.add_argument('--root',type=Path,required=True);a=p.parse_args()
if (a.worker,a.kind) not in [('opencode-05','radio'),('openclaw-04','logistics')]:raise SystemExit('Worker/experiment binding mismatch')
r=a.root.resolve()
if (r/'lab-result.json').exists():raise SystemExit('Use a new milestone directory rather than overwrite a completed result')
r.mkdir(parents=True,exist_ok=True);(r/'src').mkdir(exist_ok=True);(r/'tests').mkdir(exist_ok=True)
from simulations import radio,logistics
start=datetime.datetime.now(datetime.timezone.utc).isoformat();d=radio(a.seed) if a.kind=='radio' else logistics(a.seed)
if a.kind=='radio':
 assert all(abs(s['coverage_percent']-100*sum(p['sinr_db']>=0 for p in s['samples'])/len(s['samples']))<1e-7 for s in d['scenarios']);observation='Computed SINR coverage matches sample counts.'
else:
 assert all(f['released']==f['delivered']+f['in_transit']+f['waiting'] for p in d['policies'] for f in p['frames']);observation='Cargo conservation holds for every policy and frame.'
(r/'data.json').write_text(json.dumps(d,allow_nan=False));shutil.copy2(Path(__file__).with_name('simulations.py'),r/'src/simulations.py');shutil.copy2(__file__,r/'src/run_research.py')
(r/'tests/results.json').write_text(json.dumps({'commands':[' '.join(sys.argv)],'observations':[observation],'seed':a.seed,'started_at':start,'domain_qualified':False}));(r/'report.md').write_text('# Computed milestone\n\n'+observation+'\n\n'+'\n'.join(d['limitations']));(r/'artifact-manifest.json').write_text(json.dumps({'worker':a.worker,'task':a.run_id,'kind':a.kind,'seed':a.seed}))
cmd=[sys.executable,str(Path(__file__).with_name('prepare_result.py')),'--worker',a.worker,'--run-id',a.run_id,'--kind',a.kind,'--data',str(r/'data.json'),'--root',str(r),'--milestone','Seeded baseline and invariant checks']
for name in ['data.json','src/simulations.py','src/run_research.py','tests/results.json','report.md','artifact-manifest.json']:cmd+=['--source',name]
subprocess.run(cmd,check=True)
