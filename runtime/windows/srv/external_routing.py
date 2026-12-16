"""Versioned external routing policy. Credentials remain in native Switchyard only."""
import copy,fcntl,json,os,subprocess,time,uuid
from pathlib import Path
import station_relay
ROOT=Path('__DGX_SERVICE_ROOT__/private-routing')
KEY=Path('__DGX_WINDOWS_USER_MOUNT__/TokenFactoryDev/private/nvidia-cloud.key')
URL='__DGX_CLOUD_ORIGIN__/v1/chat/completions'
MODELS={
 'glm':dict(label='GLM 5.3',id='nvidia/zai-org/glm-5.3',context_window=524288,provider_max_input_tokens=1048576,provider_max_output_tokens=131072),
 'gpt_oss':dict(label='GPT-OSS 120B',id='nvidia/openai/gpt-oss-120b',context_window=131072,provider_max_input_tokens=131072,provider_max_output_tokens=131072),
 'kimi':dict(label='Kimi K2.6',id='nvidia/moonshotai/kimi-k2.6',context_window=262144,provider_max_input_tokens=262144,provider_max_output_tokens=131072),
 'deepseek':dict(label='DeepSeek V4 Pro',id='nvidia/deepseek-ai/deepseek-v4-pro',context_window=524288,provider_max_input_tokens=1048576,provider_max_output_tokens=384000),
 'nemotron':dict(label='Nemotron 3 Ultra',id='nvidia/nvidia/nemotron-3-ultra',context_window=524288,provider_max_input_tokens=1048576,provider_max_output_tokens=32768)}
for k,m in MODELS.items():m.update(key=k,max_concurrency=30,max_output_tokens=8192 if k in ('kimi','gpt_oss') else 32768,supports_vision=False,input_modalities=['text'],route_id='nvidia-cloud/'+k,context_source='Migrated NVIDIA authenticated catalog; total context includes output reserve')
# A deployment profile is written once, before worker services start.
_site_file = Path(__file__).with_name('site-provider.json')
SITE = json.loads(_site_file.read_text()) if _site_file.is_file() else {}
if SITE:
 KEY = Path(__file__).with_name('site-provider.credential')
 if SITE.get('base_url'): URL = SITE['base_url'].rstrip('/') + '/chat/completions'
 if SITE.get('preset') == 'custom':
  MODELS = {key: dict(key=key, id=ident, label=ident, context_window=SITE['context_tokens'],
      provider_max_input_tokens=SITE['context_tokens'], provider_max_output_tokens=SITE['output_tokens'],
      max_output_tokens=SITE['output_tokens'], max_concurrency=SITE['concurrency'],
      route_id='nvidia-cloud/'+key, supports_vision=False, input_modalities=['text'],
      context_source='Configured provider limits') for key,ident in zip(('glm','gpt_oss','kimi','deepseek','nemotron'),SITE['models'])}
DEFAULT={'revision':0,'enabled':False,'mode':'escalations','max_concurrency':30,'timeout_seconds':180,'overflow_enabled':False,'models':{k:{'enabled':True} for k in MODELS}}
def setup():ROOT.mkdir(mode=0o700,parents=True,exist_ok=True)
def atomic(path,value):
 setup();tmp=path.with_name(path.name+'.'+uuid.uuid4().hex+'.tmp');fd=os.open(tmp,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
 with os.fdopen(fd,'w') as f:json.dump(value,f);f.flush();os.fsync(f.fileno())
 os.replace(tmp,path)
def read(path,default):
 try:return json.loads(path.read_text())
 except (OSError,ValueError):return default
def load():
 cfg=read(ROOT/'config.json',copy.deepcopy(DEFAULT))
 if type(cfg.get('enabled')) is not bool or type(cfg.get('overflow_enabled')) is not bool:return copy.deepcopy(DEFAULT)
 # Migrate the Windows cloud slot without changing the local GLM route.
 slots=cfg.setdefault('models',{})
 prior=slots.pop('glm_flash',{})
 if 'gpt_oss' in MODELS:
  slots.setdefault('gpt_oss',{'enabled':prior.get('enabled',True)})
 return cfg
def active_count(key):
 count=0
 for p in ROOT.glob(key+'-slot-*.lock'):
  with p.open('a') as f:
   try:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
   except BlockingIOError:count+=1
 return count
def model_status(cfg=None):
 cfg=cfg or load();models=[]
 for key,meta in MODELS.items():
  receipt=read(ROOT/('canary-'+key+'.json'),{});prior=receipt.get('ok') is True and receipt.get('model')==meta['id'] and (not SITE or receipt.get('endpoint')==URL);health=read(ROOT/('health-'+key+'.json'),{});cooldown=max(0,health.get('retry_after',0)-time.time())
  models.append({**meta,'enabled':cfg.get('models',{}).get(key,{}).get('enabled',True),'available':prior and KEY.is_file() and cooldown<=0,'active':active_count(key),'max_concurrency':min(meta['max_concurrency'],cfg['max_concurrency']),'health_retry_seconds':round(cooldown),'validation_status':('tool-canary-passed (Linux reference)' if receipt.get('source')=='linux-reference' else 'tool-canary-passed') if prior else 'not-tested','validation_at':receipt.get('at'),'vision_validation_status':'not-verified','max_input_tokens':meta['context_window']-meta['max_output_tokens']})
 return models
def catalog(refresh=False):return {'source':URL.rsplit('/',2)[0]+'/models','models':model_status()}
def record(**row):
 setup();row['at']=time.time();p=ROOT/'events.jsonl'
 with (ROOT/'events.lock').open('a') as lock:
  fcntl.flock(lock,fcntl.LOCK_EX)
  if p.exists() and p.stat().st_size>4*1024*1024:p.replace(ROOT/'events.previous.jsonl')
  with p.open('a') as f:f.write(json.dumps(row)+'\n')
def eligible(reason,cfg=None):
 cfg=cfg or load()
 if not cfg['enabled']:return False
 if reason.startswith(('beam-quality-escalation:','beam-response-escalation:','local-context-overflow:','local-modality-unavailable:','quality-escalation:','context-overflow:')):return True
 return cfg.get('overflow_enabled',False) and reason.startswith(('local-overload:','beam-unavailable:','local-unavailable:','latency-overflow:'))
def status():
 from model_registry import snapshot
 cfg=load();models=model_status(cfg);rows=[]
 try:
  with (ROOT/'events.jsonl').open('rb') as f:f.seek(max(0,f.seek(0,2)-256000));raw=f.read().splitlines()
  for line in raw:
   try:rows.append(json.loads(line))
   except ValueError:pass
 except OSError:pass
 requests=[r for r in rows if r.get('event')=='request']
 return {'config':cfg,'switchyard_enabled':snapshot()['routingEnabled'],'can_manage':True,'models':models,'provider_policy':SITE.get('policy'),'switchyard_control':('Provider policy: '+SITE['policy']+'; balancing: '+SITE['balance']) if SITE.get('preset')=='custom' else 'Local latency and capacity routing; external escalation/overflow only when enabled','provider_preset':SITE.get('preset','default'),'endpoint':URL,'model':MODELS['glm']['id'],'credential_present':KEY.is_file(),'active':sum(m['active'] for m in models),'recent_requests':len(requests),'recent_successes':sum(r.get('ok',False) for r in requests),'recent_fallbacks':sum(r.get('event')=='fallback' for r in rows),'recent':requests[-20:],'canary':{'ok':any(m['available'] and m['enabled'] for m in models),'scope':'Prior Linux provider validation unless explicitly retested on Station'},'adapter_loaded':True,'adapter_scope':{'fleet':True,'deployment':'windows-dgx-station'},'catalog':catalog()}
def payload(data,key):
 if key not in MODELS:raise ValueError('Unknown model')
 allowed=('messages','tools','tool_choice','parallel_tool_calls','temperature','top_p','stop','response_format','seed','frequency_penalty','presence_penalty','stream')
 body={k:copy.deepcopy(data[k]) for k in allowed if k in data};body.update(model=MODELS[key]['route_id'],max_tokens=max(1,min(MODELS[key]['max_output_tokens'],int(data.get('max_tokens') or 4096))))
 if body.get('stream'):body['stream_options']={'include_usage':True}
 return body
def update(action,revision,options=None):
 setup()
 with (ROOT/'config.lock').open('a') as lock:
  fcntl.flock(lock,fcntl.LOCK_EX);cfg=load()
  if type(revision) is not int:raise ValueError('Invalid routing revision')
  if action in ('enable','disable') and cfg['enabled'] == (action=='enable'):
   return status()
  if revision!=cfg['revision']:raise ValueError('Configuration changed; refresh before saving')
  nxt=copy.deepcopy(cfg)
  if action=='enable':
   if not KEY.is_file():raise ValueError('Hosted inference credentials are unavailable.')
   if not any(m['enabled'] and m['validation_status'].startswith('tool-canary-passed') for m in model_status(cfg)):
    raise ValueError('Select a verified hosted model before enabling external inference.')
   nxt['enabled']=True
  elif action=='disable':nxt['enabled']=False
  elif action=='model':
   if not isinstance(options,dict) or set(options)!={'model','enabled'} or options['model'] not in MODELS or type(options['enabled']) is not bool:raise ValueError('Known model and boolean enabled required')
   if options['enabled'] and not next(m for m in model_status(cfg) if m['key']==options['model'])['available']:raise ValueError('Run a successful model test first')
   nxt['models'][options['model']]['enabled']=options['enabled']
  elif action=='capacity':
   if not isinstance(options,dict) or set(options)!={'max_concurrency'} or type(options['max_concurrency']) is not int or not 1<=options['max_concurrency']<=30:raise ValueError('Endpoint capacity must be an integer from 1 to 30')
   nxt['max_concurrency']=options['max_concurrency']
  elif action=='save':
   if not isinstance(options,dict) or set(options)!={'overflow_enabled'} or type(options['overflow_enabled']) is not bool:raise ValueError('A boolean overflow_enabled is required')
   nxt['overflow_enabled']=options['overflow_enabled']
  elif action=='rollback':
   if not (ROOT/'previous.json').exists():raise ValueError('No previous configuration')
   nxt=read(ROOT/'previous.json',cfg)
  else:raise ValueError('Unknown action')
  nxt.update(revision=cfg['revision']+1,updated_at=time.time());atomic(ROOT/'previous.json',cfg);atomic(ROOT/'config.json',nxt);record(event='config',action=action,revision=nxt['revision'])
 return status()
def transport_url():
 return station_relay.url(bool(SITE.get('has_key')))

def canary(key='glm'):
 """Explicit UI test action only. Never called automatically by status or enable."""
 if key not in MODELS:raise ValueError('Unknown model')
 body=payload({'messages':[{'role':'user','content':'Call report_result with value 4.'}],'max_tokens':512,'tools':[{'type':'function','function':{'name':'report_result','description':'Report arithmetic result','parameters':{'type':'object','properties':{'value':{'type':'integer'}},'required':['value']}}}],'tool_choice':{'type':'function','function':{'name':'report_result'}}},key)
 start=time.monotonic();checks=[]
 for stream in (False,True):
  body['stream']=stream
  if stream:body['stream_options']={'include_usage':True}
  else:body.pop('stream_options',None)
  try:
   p=subprocess.run(station_relay.curl()+['--max-time','45','-H','Content-Type: application/json','-H','x-switchyard-origin: explicit-operator-canary','--data-binary','@-',transport_url()],input=json.dumps(body),capture_output=True,text=True,timeout=48)
   if p.returncode:raise RuntimeError('Transport error')
   if stream:
    objects=[json.loads(line[6:]) for line in p.stdout.splitlines() if line.startswith('data: ') and line.strip()!='data: [DONE]'];parts={}
    for obj in objects:
     for choice in obj.get('choices',[]):
      for call in choice.get('delta',{}).get('tool_calls') or []:
       entry=parts.setdefault(call.get('index',0),{'name':'','arguments':''});fn=call.get('function',{});entry['name']+=fn.get('name','');entry['arguments']+=fn.get('arguments','')
    calls=list(parts.values());done='data: [DONE]' in p.stdout
   else:
    obj=json.loads(p.stdout);calls=[c['function'] for c in obj['choices'][0]['message'].get('tool_calls') or []];done=True
   ok=done and any(c['name']=='report_result' and json.loads(c['arguments']).get('value')==4 for c in calls);checks.append({'stream':stream,'ok':ok})
  except Exception as exc:checks.append({'stream':stream,'ok':False,'error':type(exc).__name__})
 result={'at':time.time(),'ok':all(x['ok'] for x in checks),'seconds':round(time.monotonic()-start,2),'model':MODELS[key]['id'],'model_key':key,'endpoint':URL,'source':'station-explicit-canary','checks':checks};atomic(ROOT/('canary-'+key+'.json'),result);return result

class Reservation:
 def __init__(self,handles):self.handles=handles
 def close(self):
  for handle in self.handles:handle.close()
  self.handles=[]
 def __enter__(self):return self
 def __exit__(self,*args):self.close()
def reserve(key,cfg=None):
 """Bound total cloud concurrency; caller closes after its existing stream ends."""
 cfg=cfg or load()
 if key not in MODELS or not cfg['enabled'] or not cfg['models'][key]['enabled']:return None
 setup();handles=[]
 for prefix,limit in [('all',cfg['max_concurrency']),(key,MODELS[key]['max_concurrency'])]:
  acquired=None
  for i in range(limit):
   f=(ROOT/(prefix+'-slot-'+str(i)+'.lock')).open('a')
   try:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB);acquired=f;break
   except BlockingIOError:f.close()
  if acquired is None:
   for f in handles:f.close()
   return None
  handles.append(acquired)
 return Reservation(handles)
def report_failure(key,error_class):
 if key in MODELS:atomic(ROOT/('health-'+key+'.json'),{'retry_after':time.time()+30,'error_class':str(error_class)[:80]})
