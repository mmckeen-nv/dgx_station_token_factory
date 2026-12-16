import time,json,datetime,urllib.request
from pathlib import Path
from local_telemetry import events
import model_registry
import external_routing
R=Path(__file__).resolve().parent
BOOT=str(time.time_ns())
def reset():
 try:return json.loads((R/'state/telemetry-reset.json').read_text())
 except (OSError,ValueError):return {'at':0}
def snapshot():
 now=time.time();since=reset()['at']/1000;rows=[e for e in events() if since<=e['at']<=now];done=[e for e in rows if e['kind']=='complete'];recent=[e for e in rows if e['at']>now-300];last=done[-1] if done else {}
 last_boot=max([0]+[e['at'] for e in rows if e['kind']=='server_started']);ended={e['request_id'] for e in rows if e['kind'] in ('complete','end')};active=sum(e['kind']=='request' and e['request_id'] not in ended and e['at']>max(now-1860,last_boot) for e in rows)
 try:
  with urllib.request.urlopen('http://__DGX_LOOPBACK__:18110/health',timeout=2) as r:health=json.loads(r.read() or b"{}") or {"status":"ok"}
 except Exception:health={}
 stamp=datetime.datetime.now(datetime.timezone.utc).isoformat()
 rate=last.get('decode_tps') if last and now-last['at']<60 else 0.0
 return {'outputRate':{'sampledAt':stamp,'state':'ready' if health else 'unavailable','tokensPerSecond':rate if health else None,'models':[{'model':'flint','sampledAt':stamp,'tokensPerSecond':rate if health else None},{'model':'beam','state':'unavailable','tokensPerSecond':None}]},'engineMetrics':{'models':[]},'modelName':model_registry.snapshot()['flint']['name'],'profile':'windows-dgx-station','sampledAt':datetime.datetime.now(datetime.timezone.utc).isoformat(),'totalInputTokens':sum(e['prompt_tokens'] for e in done),'totalDecodeTokens':sum(e['completion_tokens'] for e in done),'requests':len(done),'active':active,'active_workers':[e['worker'] for e in rows if e['kind']=='request' and e['request_id'] not in ended and e['at']>max(now-1860,last_boot)],'last':last,'health':health,'recent':recent,'telemetryReset':reset(),'can_manage':True}
def overview(after=0):
 s=snapshot();rows=[e for e in s['recent'] if e.get('via_switchyard')];result=[]
 for e in rows:
  if e['kind']!='request' or e['at']<=after:continue
  result.extend([{**e,'phase':'incoming','direct':False},{**e,'phase':'route','direct':False,'reason':e.get('routing',{}).get('reason','legacy-task-affinity')}])
 registry=model_registry.snapshot();router=registry['router']
 cfg=external_routing.load()
 cloud_models=[{'key':key,'enabled':cfg['enabled'] and cfg.get('models',{}).get(key,{}).get('enabled',True)} for key in external_routing.MODELS]
 return {'boot':BOOT,'cursor':max([after]+[e['at'] for e in rows]),'events':result,'streamReady':bool(s['health']) and router['available'],'updatedAt':int(time.time()*1000),'coverage':'Switchyard Stage + measured admission policy; native dispatch receipts','stats':{'incoming':sum(e['kind']=='request' for e in rows),'cloudRoutes':sum(e['kind']=='request' and e.get('model') not in ('flint','beam') for e in rows),'routesByModel':{'flint':sum(e['kind']=='request' and e.get('model','flint')=='flint' for e in rows),'beam':sum(e['kind']=='request' and e.get('model')=='beam' for e in rows)}},'policy':{'available':router['available'],'enabled':registry['routingEnabled'],'directMode':False,'externalEnabled':cfg['enabled'],'difficultyEnabled':registry['routingEnabled'],'routingMode':router['mode'],'models':registry['models']+cloud_models},'telemetryReset':s['telemetryReset']}

_original_snapshot=snapshot
def snapshot():
 import engine_metrics
 data=_original_snapshot(); measured=engine_metrics.snapshot();data["outputRate"]=measured;data["engineMetrics"]=measured
 import telemetry_accounting
 data.update(telemetry_accounting.usage());data['hardware']=telemetry_accounting.hardware()
 done=[r for r in data['recent'] if r['kind']=='complete'];req={r['request_id']:r for r in data['recent'] if r['kind']=='request'}
 def summary(key):
  vals=sorted(float(r[key]) for r in done if isinstance(r.get(key),(int,float)))
  return {'mean':sum(vals)/len(vals),'p95':vals[min(len(vals)-1,int(len(vals)*.95))],'samples':len(vals)} if vals else None
 data['latency']={key:summary(key) for key in ('queue_s','time_to_first_token_s','duration_s','end_to_end_s')}
 # Existing API-equivalent scenario, explicitly not an actual cloud bill.
 hit=measured.get('cacheHitRate');i=data['totalInputTokens'];o=data['totalDecodeTokens']
 if hit is not None:
  input_usd=(i*(1-hit)*12.5+i*hit*.625)/1e6;output_usd=o*50/1e6
  data['cloudCost']={'usd':input_usd+output_usd,'inputUsd':input_usd,'outputUsd':output_usd,'inputRate':10,'cachedInputRate':.625,'cacheWriteRate':12.5,'outputRate':50,'cachedTokens':i*hit,'uncachedTokens':i*(1-hit),'cacheFraction':hit,'partial':True,'source':'configured-comparison-scenario'}
 data['accountingNotice']='API-equivalent scenario; not a cloud bill. GPU energy is measured; electricity tariff and Windows Station purchase cost are not configured.'
 return data

# Share the expensive model and host sample across dashboard, Grafana and quality reads.
_build_snapshot = snapshot
_sample_lock = __import__('threading').Lock()
_sample = None

def snapshot():
 global _sample
 previous=_sample
 if previous and time.monotonic()-previous[0]<2:return previous[1]
 with _sample_lock:
  previous=_sample
  if previous and time.monotonic()-previous[0]<2:return previous[1]
  result=_build_snapshot()
  _sample=(time.monotonic(),result)
  return result

def quality():
 s=snapshot();rows=s['recent'];requests={r['request_id']:r for r in rows if r['kind']=='request'}
 done=[r for r in rows if r['kind']=='complete'];over=sum(requests.get(r['request_id'],{}).get('routing',{}).get('reason')=='overflow' for r in done)
 return {'updatedAt':s['sampledAt'],'escalations':sum(r['kind']=='request' and r.get('routing',{}).get('reason')=='difficulty' for r in rows),'telemetryReset':s['telemetryReset'],'overflow':{'percentage':100*over/len(done) if done else 0,'numerator':over,'denominator':len(done)}}

# The roster must render while model or host metrics providers are busy.
_fleet_activity_at=0.0
_fleet_active=[]
_fleet_lock=__import__('threading').Lock()
def fleet_activity():
 global _fleet_activity_at,_fleet_active
 with _fleet_lock:
  sampled=time.monotonic()
  if sampled-_fleet_activity_at<3:return _fleet_active
  now=time.time();since=max(reset()['at']/1000,now-1860)
  rows=[e for e in events() if since<e['at']<=now]
  ended={e['request_id'] for e in rows if e['kind'] in ('complete','end')}
  boot=max([since]+[e['at'] for e in rows if e['kind']=='server_started'])
  _fleet_active=[e['worker'] for e in rows if e['kind']=='request' and e['at']>boot and e['request_id'] not in ended]
  _fleet_activity_at=sampled
  return _fleet_active
