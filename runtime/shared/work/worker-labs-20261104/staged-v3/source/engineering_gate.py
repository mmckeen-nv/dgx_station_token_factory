"""Host-owned record-integrity gate. Does not infer physical accuracy from agent claims."""
import json,hashlib,math
from pathlib import Path
LEVELS={'geometry-only','analytical-verification','uncalibrated-simulation','calibrated-in-scope'}
def validate_engineering(root,case,approved):
 from publish_worker import safe,sha
 p=safe(root,'engineering-run.json');r=json.loads(p.read_text());project=case['campaign_project']
 if r.get('project_id')!=project['id']:raise ValueError('Engineering project identity mismatch')
 if r.get('status')!='completed':raise FileNotFoundError('Engineering prerequisite or computation incomplete; continue same project or surface blocker')
 level=r.get('fidelity')
 if level not in LEVELS:raise ValueError('Unknown physical-fidelity label')
 if level=='geometry-only' or (level=='analytical-verification' and project['family']!='verification'):raise FileNotFoundError('Geometry/benchmark is a milestone, not this engineering campaign completion')
 if not r.get('hypothesis') or not r.get('next_experiment_reason'):raise ValueError('Substantive hypothesis and evidence-based next experiment required')
 refs=r.get('artifacts',[])
 for kind in ['source','parameters','results','validation','provenance']:
  if not any(x.get('role')==kind for x in refs):raise FileNotFoundError('Missing engineering evidence: '+kind)
 for a in refs:
  if sha(safe(root,a['path']))!=a['sha256']:raise ValueError('Engineering evidence hash mismatch')
 if level in ['analytical-verification','uncalibrated-simulation','calibrated-in-scope']:
  solver=r.get('solver',{})
  if not solver.get('name') or not solver.get('version') or not solver.get('command') or solver.get('exit_code')!=0:raise ValueError('Successful solver identity/log required')
  if not any(a.get('role')=='solver-log' for a in refs):raise FileNotFoundError('Missing solver log')
  studies=r.get('verification',[])
  if not studies:raise FileNotFoundError('Verification evidence required')
  for v in studies:
   if not v.get('observable') or not v.get('units') or not v.get('criterion_origin'):raise ValueError('Verification units and preregistered criterion required')
   if not all(isinstance(v.get(k),(int,float)) and not isinstance(v.get(k),bool) and math.isfinite(v[k]) for k in ['error','tolerance']):raise ValueError('Finite verification errors/tolerances required')
   if v['error']<0 or v['tolerance']<=0 or v['error']>v['tolerance']:raise ValueError('Verification failed')
 if project['family']!='verification':
  fields=r.get('fields',{})
  if not set(project['required_fields']).issubset(fields):raise FileNotFoundError('Required physical result fields missing')
  source_paths={a['path'] for a in refs}
  for name,f in fields.items():
   if not f.get('units') or f.get('path') not in source_paths:raise ValueError('Field units or hashed artifact missing')
 if level=='calibrated-in-scope':
  # Independent receipt lives outside agent output and binds the entire result record.
  digest=hashlib.sha256(p.read_bytes()).hexdigest();f=Path(approved)/(digest+'.json')
  if not f.is_file():raise ValueError('Independent host calibration approval missing')
  receipt=json.loads(f.read_text())
  if receipt.get('record_sha256')!=digest or receipt.get('project_id')!=project['id'] or not receipt.get('reviewer') or not receipt.get('valid_scope'):raise ValueError('Calibration approval does not match this result')
 return {'engineering_record_checked':True,'fidelity':level,'domain_accepted':level=='calibrated-in-scope','scope_limited':True}
