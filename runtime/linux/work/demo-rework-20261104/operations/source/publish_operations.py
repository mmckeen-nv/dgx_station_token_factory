"""Render existing agent evidence. Does not execute agent programs or generate designs."""
from pathlib import Path
import argparse,hashlib,json,shutil,time,os
R=Path(__file__).resolve().parent

def load(p):return json.loads(p.read_text())
def latest(root,name):
 files=list(root.glob('job-*/'+name));return max(files,key=lambda p:p.stat().st_mtime) if files else None

def build(root,worker):
 sources=[]
 def read(p):
  if not p:return None
  raw=p.read_bytes();sources.append({'path':str(p.relative_to(root)),'sha256':hashlib.sha256(raw).hexdigest(),'saved_at':p.stat().st_mtime});return json.loads(raw)
 kind='factory' if worker=='windows-01' else 'logistics'
 native=latest(root,'facility-layout.json' if kind=='factory' else 'logistics-network.json')
 if native:
  d=read(native);d['visual_sampling']=[]
  for scenario in d.get('scenarios',[]):
   for field,limit in [('events',1000),('trips',600),('shipments',600),('frames',730)]:
    rows=scenario.get(field,[])
    if len(rows)>limit:
     original=len(rows);scenario[field]=[rows[round(i*(original-1)/(limit-1))] for i in range(limit)];d['visual_sampling'].append({'scenario':scenario.get('id'),'field':field,'source_count':original,'shown_count':limit,'method':'evenly spaced index sample, endpoints retained'})
  if d['visual_sampling']:d.setdefault('limitations',[]).append('Presentation traces are bounded samples of the actual saved ledger, not exact replay. Full scenario metrics are unchanged; raw source hash is retained. See visual_sampling for counts.')
  d.update(kind=kind,mode='Agent-authored facility design' if kind=='factory' else 'Agent-authored network');d.setdefault('title','Factory Planning' if kind=='factory' else 'Global Logistics')
  d['source_task']=native.parent.name
  if kind=='logistics':
   same=sorted((p for p in root.glob('job-*/logistics-network.json') if p.parent.name<native.parent.name),key=lambda p:p.parent.name,reverse=True)[:3]
   for prior in same:
    if hashlib.sha256(prior.read_bytes()).hexdigest()==sources[-1]['sha256']:
     d['source_task']=prior.parent.name;d['inherited_baseline']=True;break
  if kind=='logistics':
   for name,key in [('raw/policy_factorial.json','policy_experiment'),('experiment.json','experiment')]:
    evidence=(root/d['source_task'])/name
    if evidence.exists():d[key]=read(evidence)
   if d.get('experiment',{}).get('question'):d['research_question']=d['experiment']['question']
 elif kind=='factory':
  study=read(latest(root,'results/operator_study.json')) or {};schedule=read(latest(root,'schedules/operatorpool_sa_N3_schedule.json')) or {}
  d={'kind':kind,'title':'Factory Planning','mode':'Facility design pending · current scheduling evidence','site':{'width_m':120,'depth_m':80},'zones':[],'paths':[],'scenarios':[],'study':study,'operations':schedule.get('operations',[]),'requirements':{'product':'Air-source heat pumps','saleable_units_year':80000,'building_area_m2':9600,'shifts_day':2,'growth_percent':20,'equipment_budget_usd':18000000},'limitations':['No agent-authored facility layout has been published yet. The empty envelope is a customer requirement, not a proposed factory.','Existing operator-pool results are a synthetic job-shop baseline, not evidence of heat-pump production capacity.']}
 else:
  scenario=read(latest(root,'src/scenario_v6.json')) or read(latest(root,'src/scenario_v5.json')) or {}
  samples=read(latest(root,'raw/sample_runs.json')) or {};sweep=read(latest(root,'raw/sweep_safety_stock.json')) or {}
  d={'kind':kind,'title':'Global Logistics','mode':'Saved agent simulation · synthetic operating assumptions','nodes':[dict(p,label=p['name'],kind='port') for p in scenario.get('ports',[])],'lanes':[dict(l,mode='sea',waypoints_latlon=l['waypoints']) for l in scenario.get('sea_lanes',[])],'scenarios':[],'sweep':sweep,'limitations':[scenario.get('description','Scenario provenance unavailable'),'The baseline trace and newer safety-stock sweep are separate experiments, each with their own source hash.','Cargo markers indicate interpolated shipment progress between logged departure and arrival, not AIS tracking or physically resolved vessel positions.']}
  regions={r['port']:r['id'] for r in scenario.get('demand_regions',[])}
  for ident,run in samples.get('runs',{}).items():
   tr=run['trace'];frames=[]
   for i,inflight in enumerate(tr.get('day_intransit',[])):
    frames.append({'day':i,'pipeline':inflight,'unmet_units':tr.get('day_unmet_cum',[0]*366)[i],'nodes':[{'id':p['id'],'on_hand':tr.get('day_inventory',{}).get(regions.get(p['id']),[None]*366)[i]} for p in scenario.get('ports',[])]})
   events=[]
   for kind,assets in tr.get('events',{}).items():
    for asset,rows in assets.items():
     for e in rows:
      start=e.get('start_day',e.get('day',0));end=e.get('end_day',start+e.get('duration_days',e.get('delay_days',1)))
      events.append({'kind':kind,'asset':asset,'start_day':start,'end_day':end,'details':e})
   ships=[dict(s,units=s['qty'],**{'from':s['origin'],'to':s['dest'],'lane_ids':s['lanes']}) for s in tr.get('shipments',[])]
   d['scenarios'].append({'id':ident,'label':ident.replace('_',' ').title(),'seed':samples.get('seed'),'metrics':run['metrics'],'frames':frames,'events':events,'shipments':ships})
 d['publication_schema']=3;d['worker']=worker;d['source_origin']='guest-authoritative' if os.name=='nt' else 'host-mirror';d['sources']=sources;d['published_at']=time.time();d['revision']=hashlib.sha256(json.dumps(sources,sort_keys=True).encode()).hexdigest();return d

def publish(root,worker,out):
 d=build(root,worker);out.mkdir(parents=True,exist_ok=True)
 d['publication_task']=out.parent.name
 if d.get('source_task') and d['source_task']!=out.parent.name:
  d['mode']='Inherited completed baseline from '+d['source_task']+' · current task '+out.parent.name+' results pending'
  d['inherited_baseline']=True
 d['revision']=hashlib.sha256((d['revision']+out.parent.name+str(d.get('source_task'))).encode()).hexdigest()
 old=out/'operations-data.json'
 unchanged=old.exists() and load(old).get('revision')==d['revision'] and load(old).get('publication_schema')==3
 for n in ['index.html','studio.js','studio.css','earth.jpg']:
  if (R/n).exists() and (not (out/n).exists() or hashlib.sha256((R/n).read_bytes()).digest()!=hashlib.sha256((out/n).read_bytes()).digest()):shutil.copy2(R/n,out/n)
 if not unchanged:
  p=out/'operations-data.json';q=out/'operations-data.pending';q.write_text(json.dumps(d,allow_nan=False,separators=(',',':')));q.replace(p)
 return {'worker':worker,'sources':len(d['sources']),'revision':d['revision'],'mode':d['mode'],'out':str(out)}
def manifest(job,worker,folder='operations-studio'):
 p=job/'artifact-manifest.json'
 for attempt in range(3):
  before=p.read_bytes() if p.exists() else None
  d=json.loads(before) if before else {}
  d.update(worker=worker,task=job.name,mission='Factory Planning' if worker=='windows-01' else 'Global Logistics',entrypoint=folder+'/index.html')
  d['presentation_provenance']={'owner':'operator','purpose':'Live visualization of saved agent evidence; not an agent-authored result','data':folder+'/operations-data.json'}
  files=d.setdefault('files',[])
  for f in sorted((job/folder).glob('*')):
   n=str(f.relative_to(job)).replace('\\','/')
   if n not in files:files.append(n)
  raw=json.dumps(d,indent=2).encode()
  if raw==before:return
  q=job/'artifact-manifest.operations-pending';q.write_bytes(raw)
  if (p.read_bytes() if p.exists() else None)==before:q.replace(p);return
  q.unlink(missing_ok=True)
 raise RuntimeError('Manifest changed concurrently; defer publication')

if __name__=='__main__':
 a=argparse.ArgumentParser();a.add_argument('--workspace',type=Path,required=True);a.add_argument('--worker',choices=['openclaw-04','windows-01'],required=True);a.add_argument('--output',type=Path,required=True);x=a.parse_args();print(json.dumps(publish(x.workspace,x.worker,x.output)))
