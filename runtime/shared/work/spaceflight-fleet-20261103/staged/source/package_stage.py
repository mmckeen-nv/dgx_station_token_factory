from pathlib import Path
import json,hashlib,tarfile
R=Path(__file__).resolve().parent.parent
files=[]
for d in ['source','data','briefs','assets','vendor','preview','kernels','offline-wheels']:
 for p in sorted((R/d).rglob('*')):
  if p.is_file() and p.suffix not in ['.original','.pyc'] and '__pycache__' not in p.parts and p.name!='jwst-probe.json':files.append(p)
for n in ['README.md','requirements.txt','VALIDATION.json','INTERPOLATION-VALIDATION.json','BROWSER-VALIDATION.json','SYSTEM-VALIDATION.json','RENDER-VALIDATION.json','EPHEMERIS-CROSSCHECK.json','FAILED-CHECKS.json']:files.append(R/n)
manifest={'state':'staged_only','live_workloads_resumed':False,'red_team_modified':False,'files':[{'path':str(p.relative_to(R)),'bytes':p.stat().st_size,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()} for p in files]}
(R/'MANIFEST.json').write_text(json.dumps(manifest,indent=2))
out=R/'solar-system-staged.tar.gz'
with tarfile.open(out,'w:gz') as t:
 for p in files+[R/'MANIFEST.json']:t.add(p,arcname='staged/'+str(p.relative_to(R)))
print(json.dumps({'files':len(files),'bytes':out.stat().st_size,'archive_sha256':hashlib.sha256(out.read_bytes()).hexdigest()}))
