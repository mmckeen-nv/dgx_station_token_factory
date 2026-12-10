"""Staged Spaceflight agent workflow. Existing local inference config is read at runtime.
No API key is packaged, printed or logged. Model replies are data, never shell code.
"""
import argparse,json,os,time,datetime,urllib.request,urllib.parse,ipaddress,copy
from pathlib import Path
from mission_engine import R,init,process,atomic
from publish import publish
ALLOWED={'dry_mass_kg','propellant_mass_kg','mission','payload_description','propulsion','planning','power','model','bus_dimensions_m','communications','thermal','payload_mass_kg','target','mission_mode'}
def validate_update(c,update):
 if not isinstance(update,dict) or set(update)-ALLOWED:raise ValueError('Only bounded design/planning fields may change')
 if c['cohort']=='assigned-25' and any(k in update and update[k]!=c[k] for k in ['target','mission_mode','mission']):raise ValueError('Assigned mission objective is immutable')
 out=copy.deepcopy(c)
 for k,v in update.items():
  if isinstance(out.get(k),dict):
   if not isinstance(v,dict) or set(v)-set(out[k]):raise ValueError('Unknown nested design field')
   if k=='planning' and set(v)&{'window_start_tdb','window_end_tdb','initial_condition','autonomous_iteration_limit'}:raise ValueError('Mission window and controller policy are immutable')
   if k=='model' and set(v)&{'scale_units','qualification'}:raise ValueError('Model units and qualification label are immutable')
   out[k].update(v)
  else:out[k]=v
 for k,low,high in [('dry_mass_kg',20,10000),('propellant_mass_kg',0,20000)]:
  if not isinstance(out[k],(int,float)) or not low<=out[k]<=high:raise ValueError('Mass outside design envelope')
 out['wet_mass_kg']=out['dry_mass_kg']+out['propellant_mass_kg']
 if out['target'] not in ['mercury','venus','earth','mars','jupiter','saturn','uranus','neptune','sun']:raise ValueError('Unknown target')
 if out['mission_mode'] not in ['flyby','capture','electric','sail']:raise ValueError('Unknown mission mode')
 if out['mission_mode'] in ['flyby','capture'] and out['target'] in ['sun','earth']:raise ValueError('Unsupported arrival target')
 if len(out['bus_dimensions_m'])!=3 or not all(isinstance(v,(int,float)) and .1<=v<=30 for v in out['bus_dimensions_m']):raise ValueError('Bus envelope exceeded')
 if not 0<=out['payload_mass_kg']<=out['dry_mass_kg']:raise ValueError('Payload exceeds dry mass')
 if not .1<=out['communications']['high_gain_dish_m']<=30:raise ValueError('Antenna envelope exceeded')
 p=out['propulsion'];q=out['planning']
 if p['type'] not in ['bipropellant','cold-gas','cryogenic-concept','gridded-ion','hall-effect','monopropellant','solar-sail']:raise ValueError('Unsupported propulsion technology')
 for val,lo,hi in [(p['specific_impulse_s'],0,10000),(p['max_thrust_N'],0,200000),(p['efficiency'],.01,1),(q['preferred_transfer_years'],.2,14.8),(q['encounter_radii'],1.2,100),(q['thrust_days'],1,1500),(q['max_injection_C3_km2_s2'],0,800)]:
  if not isinstance(val,(int,float)) or not lo<=val<=hi:raise ValueError('Propulsion/planning envelope exceeded')
 if q['steering'] not in ['normal','prograde','retrograde']:raise ValueError('Unknown steering law')
 for k in ['solar_W_at_1AU','radioisotope_W','hotel_W']:
  if not 0<=out['power'][k]<=100000:raise ValueError('Power envelope exceeded')
 for k,lo,hi in [('sail_side_m',0,200),('solar_span_m',.1,200),('boom_length_m',0,100)]:
  if not isinstance(out['model'][k],(int,float)) or not lo<=out['model'][k]<=hi:raise ValueError('Geometry envelope exceeded')
 for k in ['solar_area_m2','battery_Wh']:
  if not isinstance(out['power'][k],(int,float)) or not 0<=out['power'][k]<=100000:raise ValueError('Power hardware envelope exceeded')
 for k in ['mission','payload_description']:
  if k in out and (not isinstance(out[k],str) or len(out[k])>5000):raise ValueError('Invalid text')
 return out
SYSTEM='''You are the Spaceflight Mission Lab planning agent. Operate only the supplied 30 conceptual missions. Plan realistic scientific work from 2026-11-03 to 2041-11-03. Review target residuals, numerical checks, fuel, thrust-duration and launcher limits. For assigned-25 preserve the mission goal; for agent-designed craft originate/revise a mission and detailed feasible design within the selected target/mode. Return JSON only: {"rationale": "...", "update": {...}, "next_milestone": "..."}. Updates may use only dry_mass_kg, propellant_mass_kg, mission, payload_description, propulsion, planning, power, model with existing nested keys. For the five original designs only, you may change target and mission_mode within the supported planets and flyby/capture/electric/sail modes. You may also refine bus_dimensions_m, communications, thermal and payload_mass_kg. No code, no network instructions, no validator edits. Never claim a failed trajectory is successful. Sub-km repeatability is not real prediction accuracy. Leave launch C3 cap at or below 800; choose lower-energy windows, feasible fuel/thrust, collision clearance. If convergence fails, explicitly record a numerical refinement need; do not hide it by renaming the mission. Save a substantive design rationale, not activity filler.'''
def infer(config,c,prior):
 cfg=json.loads(Path(config).expanduser().read_text());m=cfg.get('model',cfg);url=m['base_url'].rstrip('/')+'/chat/completions';key=m.get('api_key','');host=urllib.parse.urlparse(url).hostname
 if host not in ['localhost','host.docker.internal']:
  try:local=ipaddress.ip_address(host).is_private
  except ValueError:local=False
  if not local:raise ValueError('Use the existing local Switchyard endpoint, not direct public inference')
 model=m.get('default') or m.get('model') or m.get('name')
 if not model:raise ValueError('Set model.default/model in runtime config')
 payload=dict(model=model,messages=[{'role':'system','content':SYSTEM},{'role':'user','content':json.dumps({'specifications':c,'previous_validation':prior})}],temperature=.35,max_tokens=min(6000,m.get('max_tokens',6000)))
 req=urllib.request.Request(url,data=json.dumps(payload).encode(),headers={'Content-Type':'application/json',**({'Authorization':'Bearer '+key} if key else {})})
 with urllib.request.urlopen(req,timeout=600) as res:response=json.load(res)
 text=response['choices'][0]['message']['content'].strip()
 if text.startswith('```'):text=text.split('\n',1)[1].rsplit('```',1)[0]
 obj=json.loads(text)
 if not isinstance(obj.get('rationale'),str) or not isinstance(obj.get('next_milestone'),str):raise ValueError('Missing agent rationale/milestone')
 return obj,dict(model=response.get('model',model),usage=response.get('usage'),request_id=response.get('id'))
def held(extra):return any(p.exists() for p in [R/'STOP',R/'DRAIN',R/'PAUSE_WORK',*map(Path,extra)])
def run(a):
 if held(a.hold):raise RuntimeError('Operator hold is active')
 lock=R/'agent-active.lock';fd=os.open(lock,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600);os.write(fd,str(os.getpid()).encode());os.close(fd)
 try:
  init();fleetpath=R/'data/fleet-specifications.json';statepath=R/'agent-checkpoint.json';checkpoint=json.loads(statepath.read_text()) if statepath.exists() else {'turns':{},'events':[]};fleet=json.loads(fleetpath.read_text())
  for cycle in range(a.cycles):
   for index,c in enumerate(fleet):
    if held(a.hold):return
    if a.id and c['id']!=a.id:continue
    root=R/'runs'/c['id'];root.mkdir(parents=True,exist_ok=True)
    if (root/'active.lock').exists():continue
    turn=checkpoint['turns'].get(c['id'],0)
    if turn>=3:continue
    prior=json.loads((root/'validation.json').read_text()) if (root/'validation.json').exists() else None
    if turn and prior and prior['numerical_passed'] and prior['requirements_passed']:continue
    try:
     previous_error=json.loads((root/'last-agent-error.json').read_text()) if (root/'last-agent-error.json').exists() else None
     action,receipt=infer(a.config,c,{'validation':prior,'previous_agent_error':previous_error})
     if held(a.hold):return
     revised=validate_update(c,action.get('update',{}))
    except Exception as exc:
     checkpoint['turns'][c['id']]=turn+1
     error={'id':c['id'],'status':'agent-decision-rejected','type':type(exc).__name__,'detail':str(exc)[:400]}
     checkpoint['events'].append(error);atomic(root/'last-agent-error.json',error);atomic(statepath,checkpoint);continue
    revised['_refine_steps']=bool(prior and not prior['numerical_passed']);revised['design_origin']='Runtime agent revision '+str(turn+1)+'; see dated agent-decision evidence'
    archive=root/'revisions'/str(turn+1);archive.mkdir(parents=True,exist_ok=True)
    for name in ['flight-plan.json','result.json','validation.json','progress.json']:
     if (root/name).exists():(archive/name).write_bytes((root/name).read_bytes())
    atomic(archive/'agent-decision.json',dict(action=action,inference=receipt,utc=datetime.datetime.now(datetime.timezone.utc).isoformat()));atomic(archive/'previous-specifications.json',c)
    fleet[index]=revised;atomic(fleetpath,fleet);checkpoint['turns'][c['id']]=turn+1;atomic(statepath,checkpoint)
    result=process(revised);checkpoint['events'].append(result);atomic(statepath,checkpoint)
    from build_models import build
    if result['status'] not in ['failed','locked']:
     build()
     from diagnostics import main as diagnose
     diagnose()
    publish(a.output)
 finally:lock.unlink(missing_ok=True)
if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--config',required=True);p.add_argument('--id');p.add_argument('--cycles',type=int,default=1);p.add_argument('--hold',action='append',default=[]);p.add_argument('--output',default=str(R/'preview'));a=p.parse_args();a.cycles=max(1,min(a.cycles,3));run(a)
