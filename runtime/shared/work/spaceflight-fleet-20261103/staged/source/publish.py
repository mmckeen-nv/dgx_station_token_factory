"""Atomic, offline artifact publication. Never changes simulation validation verdicts."""
from pathlib import Path
import argparse,json,shutil,hashlib,datetime
R=Path(__file__).resolve().parent.parent
LIMITS='15-body Newtonian gravity from JPL ephemerides; point-mass bodies and spherical collision bounds. Electric thrust includes inverse-square power and fuel; sails use an ideal reflective model. Injection is an external launch-service assumption, not ascent simulation. Capture burns are impulse approximations subject to fuel and duration checks. No general relativity, high-order gravity, atmospheric flight, uncertainty ensemble or navigation-error model. Kilometre units and numerical convergence do not establish kilometre-level physical prediction accuracy. Craft are conceptual designs, not flight-qualified hardware. Live Hermes execution is staged.'
def write(p,obj):
 p.parent.mkdir(parents=True,exist_ok=True);tmp=p.with_suffix(p.suffix+'.tmp');tmp.write_text(json.dumps(obj,separators=(',',':'),allow_nan=False));tmp.replace(p)
def publish(out):
 out=Path(out);out.mkdir(parents=True,exist_ok=True)
 for src,dst in [('fleet.html','solar.html'),('fleet.html','space.html'),('fleet.js','fleet.js'),('fleet.css','fleet.css'),('visual-effects.js','visual-effects.js'),('mission.css','mission.css'),('dynamics.js','dynamics.js')]:shutil.copy2(R/'source'/src,out/dst)
 from render_catalog import render as render_earth
 render_earth(out/'encounters.html')
 e=out/'encounters.html';e.write_text(e.read_text().replace('<nav>','<nav><a href="space.html" style="padding:12px;color:#b2e47c">30-spacecraft mission lab</a>'))
 for folder in ['assets','vendor','models']:
  shutil.copytree(R/folder,out/folder,dirs_exist_ok=True)
 for file in ['EPHEMERIS-VALIDATION.json','STAR-VALIDATION.json','MODEL-VALIDATION.json','MISSION-SUMMARY.json']:
  if (R/file).exists():shutil.copy2(R/file,out/file)
 shutil.copy2(R/'data/star-field.json',out/'star-field.json')
 fleet=json.loads((R/'data/fleet-specifications.json').read_text());missions=[];checks=[]
 for c in fleet:
  ident=c['id'];base=R/'runs'/ident;row=dict(id=ident,name=c['name'],radius_km=0,kind='Mission simulation',specifications=c,model_url='models/'+ident+'.glb',status='awaiting-planning')
  write(out/'specs'/f'{ident}.json',c)
  if (base/'result.json').exists():
   result=json.loads((base/'result.json').read_text());row.update(result);row['result_url']='runs/'+ident+'/result.json'
   for file in ['result.json','validation.json','flight-plan.json','progress.json','diagnostics.json']:
    if (base/file).exists():write(out/'runs'/ident/file,json.loads((base/file).read_text()))
   progress=json.loads((base/'progress.json').read_text()) if (base/'progress.json').exists() else {}
   if progress.get('stage') not in [None,'complete']:
    row['status']='previous result · '+progress['stage'];row['notes']=row.get('notes',[])+['Latest attempt: '+progress.get('error',progress['stage'])]
   checks.append(dict(id=ident,status=row['status'],numerical=row['numerical_passed'],requirements=row['mission_requirements_passed']))
  elif (base/'progress.json').exists():row['status']=json.loads((base/'progress.json').read_text())['stage']
  missions.append(row)
 version=hashlib.sha256(json.dumps(missions,sort_keys=True).encode()).hexdigest()[:16]
 data=dict(objects=json.loads((R/'data/planets.json').read_text()),known=json.loads((R/'data/known-objects.json').read_text()) if (R/'data/known-objects.json').exists() else [],missions=missions,version=version,epoch_jd_tdb=2461347.5,coverage=[0,473385600],completed=sum(c['numerical'] for c in checks),limits=LIMITS)
 write(out/'fleet-data.json',data);write(out/'publication.json',dict(version=version,updated_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),generated=len(checks),numerically_checked=data['completed'],total=30,agent_execution='runtime agent evidence present' if (R/'agent-checkpoint.json').exists() else 'staged',checks=checks))
 print(json.dumps({'published':str(out),'trajectories':len(checks),'numeric_pass':data['completed'],'requirements_pass':sum(c['requirements'] for c in checks)}))
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--output',default=R/'preview');a=p.parse_args();publish(a.output)
