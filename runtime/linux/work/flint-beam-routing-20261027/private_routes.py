"""Live, versioned hosted escalation target. Credentials never enter the registry."""
from overview_events import emit as overview_emit
import copy,fcntl,json,os,time,uuid,urllib.request,urllib.error,math,threading
from pathlib import Path
ROOT=Path('__DGX_LINUX_HOME__/work/flint-beam-routing-20261027/private-routing')
KEY=Path('__DGX_LINUX_HOME__/.config/swarm-routing/credentials/nvidia-glm-flash.key')
URL='__DGX_CLOUD_ORIGIN__/v1/chat/completions'
MODEL='nvidia/zai-org/glm-5.3'
MODELS={
 'glm':{'key':'glm','label':'GLM 5.3','id':MODEL,'context_window':524288,'provider_max_input_tokens':1048576,'provider_max_output_tokens':131072},
 'glm_flash':{'key':'glm_flash','label':'GLM 5.3 Flash','id':'nvidia/zai-org/glm-5.3-flash','context_window':524288,'provider_max_input_tokens':1048576,'provider_max_output_tokens':131072},
 'kimi':{'key':'kimi','label':'Kimi K2.6','id':'nvidia/moonshotai/kimi-k2.6','context_window':262144,'provider_max_input_tokens':262144,'provider_max_output_tokens':131072},
 'deepseek':{'key':'deepseek','label':'DeepSeek V4 Pro','id':'nvidia/deepseek-ai/deepseek-v4-pro','context_window':524288,'provider_max_input_tokens':1048576,'provider_max_output_tokens':384000},
 'nemotron':{'key':'nemotron','label':'Nemotron 3 Ultra','id':'nvidia/nvidia/nemotron-3-ultra','context_window':524288,'provider_max_input_tokens':1048576,'provider_max_output_tokens':32768}}
for model in MODELS.values():model.update(max_concurrency=30,max_output_tokens=32768,context_source='Authenticated NVIDIA /v1/models; configured total includes output reserve')
MODELS['kimi'].update(max_output_tokens=8192,output_limit_evidence='8192 accepted; 16384 and 32768 returned provider404 despite catalog metadata')
for key,model in MODELS.items():
 model.update(supports_vision=key in ('glm','glm_flash','kimi'),input_modalities=['text','image'] if key in ('glm','glm_flash','kimi') else ['text'])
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
      context_source='Configured provider limits') for key,ident in zip(('glm','glm_flash','kimi','deepseek','nemotron'),SITE['models'])}
DEFAULT={'revision':0,'enabled':False,'mode':'escalations','max_concurrency':30,'timeout_seconds':180,'overflow_enabled':False}
class NoRedirect(urllib.request.HTTPRedirectHandler):
 def redirect_request(self,*args,**kwargs):return None
OPENER=urllib.request.build_opener(NoRedirect)
def atomic(path,value):
 tmp=path.with_name(path.name+'.'+uuid.uuid4().hex+'.tmp')
 fd=os.open(tmp,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
 with os.fdopen(fd,'w') as f:json.dump(value,f);f.flush();os.fsync(f.fileno())
 os.replace(tmp,path)
def setup():ROOT.mkdir(mode=0o700,parents=True,exist_ok=True)
def load():
 try:
  value=json.loads((ROOT/'config.json').read_text())
  assert type(value['enabled']) is bool and value['mode']=='escalations'
  assert type(value['max_concurrency']) is int and 1<=value['max_concurrency']<=30 and 10<=value['timeout_seconds']<=600
  value['models']={k:{'enabled':True,**value.get('models',{}).get(k,{})} for k in MODELS}
  return value
 except (OSError,ValueError,KeyError,AssertionError,TypeError):return {**DEFAULT,'models':{k:{'enabled':True} for k in MODELS}}
def eligible(reason,cfg=None):
 cfg=cfg or load()
 if reason=='site-provider-first':return SITE.get('policy')=='provider-first'
 if reason.startswith(('beam-quality-escalation:','beam-response-escalation:','local-context-overflow:','local-modality-unavailable:')):return True
 return bool(cfg.get('overflow_enabled')) and reason.startswith(('local-overload:','beam-unavailable:'))
pressure_lock=threading.Lock();pressure_cache={'at':0,'busy':False}
def local_pressure():
 with pressure_lock:
  if time.monotonic()-pressure_cache['at']<1:return dict(pressure_cache)
  value={'at':time.monotonic(),'busy':False,'source':'Beam scheduler'}
  try:
   with urllib.request.urlopen('http://__DGX_LOOPBACK__:8005/metrics',timeout=2) as h:raw=h.read(2*1024*1024).decode()
   totals={'running':0.0,'waiting':0.0};found=set()
   for line in raw.splitlines():
    for key,metric in [('running','vllm:num_requests_running'),('waiting','vllm:num_requests_waiting')]:
     if line.startswith(metric+'{') or line.startswith(metric+' '):
      number=float(line.rsplit(' ',1)[-1])
      if not math.isfinite(number) or number<0:raise ValueError('Invalid pressure metric')
      totals[key]+=number;found.add(key)
   if len(found)!=2:raise ValueError('Missing scheduler metrics')
   value.update(totals);value['busy']=totals['waiting']>0 or totals['running']>=10
  except Exception:value.update(source='scheduler unavailable; try local request before cloud',busy=False)
  pressure_cache.clear();pressure_cache.update(value);return dict(value)
def catalog(refresh=False):
 # Four reviewed targets only. Provider IDs and caps cannot be set by a browser.
 return {'source':URL.rsplit('/',2)[0]+'/models','models':model_status(load())}
def active_count(key):
 busy=0
 for i in range(30):
  p=ROOT/(key+'-slot-'+str(i)+'.lock')
  if not p.exists():continue
  with p.open('a') as f:
   try:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
   except BlockingIOError:busy+=1
 return busy
def model_status(cfg):
 result=[]
 for k,m in MODELS.items():
  ok=False
  try:
   receipt=json.loads((ROOT/('canary-'+k+'.json')).read_text());ok=receipt.get('ok') and receipt.get('model')==m['id'] and (not SITE or receipt.get('endpoint')==URL)
  except (OSError,ValueError):pass
  cooldown=0
  try:cooldown=max(0,json.loads((ROOT/('health-'+k+'.json')).read_text()).get('retry_after',0)-time.time())
  except (OSError,ValueError,TypeError):pass
  vision_ok=False
  if m.get('supports_vision'):
   try:
    receipt=json.loads((ROOT/('vision-'+k+'.json')).read_text());vision_ok=receipt.get('ok') is True and receipt.get('model')==m['id'] and receipt.get('endpoint')==URL
   except (OSError,ValueError):pass
  result.append(dict(m,supports_vision=vision_ok,vision_validation_status='synthetic-image-tool-canary-passed' if vision_ok else 'not-verified',health_retry_seconds=round(cooldown),enabled=bool(cfg['models'][k]['enabled']),available=ok and KEY.is_file() and cooldown<=0,active=active_count(k),validation_status='tool-canary-passed' if ok else 'not-tested',max_input_tokens=m['context_window']-m['max_output_tokens']))
 return result
def record(**row):
 setup();row['at']=time.time()
 with (ROOT/'events.jsonl').open('a') as f:
  fcntl.flock(f,fcntl.LOCK_EX);f.write(json.dumps(row)+'\n')
def reserve(cfg,key='glm'):
 setup()
 from contextlib import ExitStack
 locks=ExitStack()
 for prefix,limit in [('all',cfg['max_concurrency']),(key,MODELS[key]['max_concurrency'])]:
  for i in range(limit):
   f=(ROOT/(prefix+'-slot-'+str(i)+'.lock')).open('a')
   try:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
   except BlockingIOError:f.close();continue
   locks.enter_context(f);break
  else:locks.close();return None
 return locks
def payload(data,key='glm'):
 # Explicit OpenAI-compatible fields; strip local engine extensions and template options.
 allowed=('messages','tools','tool_choice','parallel_tool_calls','temperature','top_p','stop','response_format','seed','frequency_penalty','presence_penalty','stream')
 body={k:copy.deepcopy(data[k]) for k in allowed if k in data}
 body.update(model=MODELS[key]['id'],max_tokens=max(1,min(MODELS[key]['max_output_tokens'],int(data.get('max_tokens') or 32768))))
 if body.get('stream'):body['stream_options']={'include_usage':True}
 return body
def send(data,cfg,key='glm'):
 credential=KEY.read_text().strip()
 if not credential:raise RuntimeError('Credential unavailable')
 req=urllib.request.Request(URL,json.dumps(payload(data,key)).encode(),headers={'Authorization':'Bearer '+credential,'Content-Type':'application/json'})
 return OPENER.open(req,timeout=cfg['timeout_seconds'])
class Response:
 def __init__(self,h,slot,cfg,w,reason,key):
  self.key=key
  self.h=h;self.slot=slot;self.cfg=cfg;self.w=w;self.status=h.status;self.headers=h.headers;self.selected_model=MODELS[key]['id'];self.route_reason=('private-escalation:' if eligible(reason,{'overflow_enabled':False}) else 'private-overflow:')+reason;self.start=getattr(h,'routing_started',time.monotonic());self.stream_start=time.monotonic();self.closed=False;self.ok=False;self.usage=None;self.finish=None
 def __enter__(self):return self
 def __exit__(self,*args):self.close()
 def observe(self,obj):
  if obj.get('error'):raise RuntimeError('Hosted response error')
  self.usage=obj.get('usage') or self.usage
  for c in obj.get('choices',[]):self.finish=c.get('finish_reason') or self.finish
 def read(self):
  raw=self.h.read();self.observe(json.loads(raw));self.ok=self.finish in ('stop','tool_calls','length');return raw
 def __iter__(self):
  done=False
  try:
   for line in self.h:
    if time.monotonic()-self.start>self.cfg['timeout_seconds']:raise TimeoutError('Hosted response deadline')
    if line.startswith(b'data: '):
     if line.strip()==b'data: [DONE]':done=True
     else:self.observe(json.loads(line[6:]))
    yield line
   if not done or not self.finish:raise RuntimeError('Incomplete hosted stream')
   self.ok=self.finish in ('stop','tool_calls','length')
  finally:self.close()
 def close(self):
  if self.closed:return
  self.closed=True
  try:self.h.close()
  finally:
   self.slot.close()
   record(event='request',worker=self.w['id'],task=self.w.get('task'),model=self.selected_model,model_key=self.key,revision=self.cfg['revision'],ok=self.ok,finish_reason=self.finish,usage=self.usage,seconds=round(time.monotonic()-self.start,3),stream_seconds=round(time.monotonic()-self.stream_start,3),route_reason=self.route_reason)
def try_open(w,data,reason,telemetry=None):
 cfg=load()
 from routed_transport import config as routing_config
 if not routing_config().get('enabled') or not cfg['enabled'] or not eligible(reason,cfg):return None
 from context_budget import external_counts
 from routing_policy import choose_external
 if SITE.get('preset') == 'custom':
  # Conservative byte budget includes the serialized tool definitions.
  counts=dict.fromkeys(MODELS,len(json.dumps(data,ensure_ascii=False).encode())+2048)
 else:counts=external_counts(data)
 candidates=[];weights=[]
 from context_budget import text_only
 vision=not text_only(data)
 for m in model_status(cfg):
  k=m['key']
  if (not vision or m.get('supports_vision')) and m['enabled'] and m['available'] and m['active']<m['max_concurrency'] and counts.get(k,10**9)+payload(data,k)['max_tokens']<=m['context_window']:
   candidates.append(k);weights.append(m['max_concurrency']-m['active'])
 if not candidates:return None
 try:
  decision=choose_external(data,w['id']+':'+str(w.get('task')),candidates,weights)
  record(event='switchyard-selection',worker=w['id'],algorithm=decision['algorithm'],eligible=candidates,selected=decision['targets'],reason=reason)
 except Exception as e:
  record(event='fallback',worker=w['id'],reason='switchyard:'+type(e).__name__);return None
 for k in decision['targets']:
  slot=reserve(cfg,k)
  if slot is None:continue
  try:
   overview_emit(w,'route',model=k,reason=reason,source=decision['algorithm'])
   started=time.monotonic();h=send(data,cfg,k);h.routing_started=started;atomic(ROOT/('health-'+k+'.json'),{'retry_after':0})
   if telemetry is not None:telemetry.selected(k)
   return Response(h,slot,cfg,w,reason,k)
  except Exception as e:
   slot.close();atomic(ROOT/('health-'+k+'.json'),{'retry_after':time.time()+30,'error_class':type(e).__name__});record(event='fallback',reason=type(e).__name__,model=MODELS[k]['id'],model_key=k,revision=cfg['revision'],worker=w['id'])
 return None
 # Streaming failures after response headers are committed are never replayed.
def status():
 from routed_transport import config as routing_config
 cfg=load();rows=[]
 try:
  with (ROOT/'events.jsonl').open('rb') as f:f.seek(max(0,f.seek(0,2)-256000));raw=f.read().splitlines()
  for line in raw:
   try:rows.append(json.loads(line))
   except ValueError:pass
 except OSError:pass
 requests=[r for r in rows if r.get('event')=='request'];recent=requests[-20:]
 models=model_status(cfg);busy=sum(m['active'] for m in models)
 scope={}
 try:scope=json.loads((ROOT/'adapter-ready.json').read_text())
 except (OSError,ValueError):pass
 test=None
 try:test={'ok':any(m['available'] and m['enabled'] for m in model_status(cfg)),'at':time.time()}
 except (OSError,ValueError):pass
 return {'config':cfg,'switchyard_enabled':routing_config().get('enabled') is True,'models':models,'provider_policy':SITE.get('policy'),'switchyard_control':('Provider policy: '+SITE['policy']+'; balancing: '+SITE['balance']) if SITE.get('preset')=='custom' else 'Local compatible capacity first; libsy Stage locals; capability/task-ranked libsy hosted targets; disabled pins Beam','provider_preset':SITE.get('preset','default'),'endpoint':URL,'model':next(iter(MODELS.values()))['id'],'credential_present':KEY.is_file(),'active':busy,'recent_requests':len(requests),'recent_successes':sum(r.get('ok',False) for r in requests),'recent_fallbacks':sum(r.get('event')=='fallback' for r in rows),'recent':recent,'canary':test,'adapter_loaded':bool(scope.get('fleet')),'adapter_scope':scope,'catalog':catalog(),'local_pressure':local_pressure()}
def canary(key='glm'):
 if key not in MODELS:raise ValueError('Unknown model')
 setup();cfg=dict(DEFAULT);cfg['timeout_seconds']=45;start=time.monotonic()
 results=[]
 for stream in (False,True):
  body={'messages':[{'role':'user','content':'Call report_result with value 4.'}],'max_tokens':32768,'stream':stream,'tools':[{'type':'function','function':{'name':'report_result','description':'Report arithmetic result','parameters':{'type':'object','properties':{'value':{'type':'integer'}},'required':['value']}}}],'tool_choice':{'type':'function','function':{'name':'report_result'}}}
  try:
   with send(body,cfg,key) as h:
    raw=h.read()
    if stream:
     objects=[json.loads(line[6:]) for line in raw.splitlines() if line.startswith(b'data: ') and line.strip()!=b'data: [DONE]'];calls={}
     for obj in objects:
      for c in obj.get('choices',[]):
       for t in c.get('delta',{}).get('tool_calls') or []:
        x=calls.setdefault(t.get('index',0),{'name':'','arguments':''});fn=t.get('function',{});x['name']+=fn.get('name','');x['arguments']+=fn.get('arguments','')
     passed=b'data: [DONE]' in raw and any(x['name']=='report_result' and json.loads(x['arguments']).get('value')==4 for x in calls.values())
    else:
     obj=json.loads(raw);calls=obj['choices'][0]['message'].get('tool_calls') or [];passed=any(c['function']['name']=='report_result' and json.loads(c['function']['arguments']).get('value')==4 for c in calls)
    results.append({'stream':stream,'ok':passed,'status':h.status})
  except Exception as e:results.append({'stream':stream,'ok':False,'error':type(e).__name__})
 result={'at':time.time(),'ok':all(x['ok'] for x in results),'seconds':round(time.monotonic()-start,2),'checks':results};result.update(model=MODELS[key]['id'],model_key=key,endpoint=URL);atomic(ROOT/('canary-'+key+'.json'),result);return result
def update(action,revision,options=None):
 setup()
 with (ROOT/'config.lock').open('a') as f:
  fcntl.flock(f,fcntl.LOCK_EX);cfg=load()
  if type(revision) is not int:raise ValueError('Invalid routing revision')
  if action in ('enable','disable') and cfg['enabled'] == (action=='enable'):
   return status()
  if revision!=cfg['revision']:raise ValueError('Configuration changed; refresh before saving')
  if action not in ('enable','disable','rollback','save','capacity','model'):raise ValueError('Unknown action')
  nextcfg=dict(cfg)
  if action=='enable':
   if not KEY.is_file():raise ValueError('Hosted inference credentials are unavailable.')
   if not any(m['enabled'] and m['validation_status'].startswith('tool-canary-passed') for m in model_status(cfg)):
    raise ValueError('Select a verified hosted model before enabling external inference.')
   if not (ROOT/'adapter-ready.json').exists() or not json.loads((ROOT/'adapter-ready.json').read_text()).get('fleet'):raise ValueError('Fleet adapter migration is still pending')
   nextcfg['enabled']=True
  elif action=='model':
   if not isinstance(options,dict) or set(options)!={'model','enabled'} or options['model'] not in MODELS or type(options['enabled']) is not bool:raise ValueError('Known model and boolean enabled required')
   k=options['model']
   if options['enabled'] and not next(m for m in model_status(cfg) if m['key']==k)['available']:raise ValueError('Run a successful model test first')
   nextcfg=copy.deepcopy(cfg);nextcfg['models'][k]['enabled']=options['enabled']
  elif action=='disable':nextcfg['enabled']=False
  elif action=='capacity':
   if not isinstance(options,dict) or set(options)!={'max_concurrency'} or type(options['max_concurrency']) is not int or not 1<=options['max_concurrency']<=30:raise ValueError('Endpoint capacity must be an integer from 1 to 30')
   nextcfg['max_concurrency']=options['max_concurrency']
  elif action=='save':
   if not isinstance(options,dict) or set(options)!={'overflow_enabled'} or type(options['overflow_enabled']) is not bool:raise ValueError('A boolean overflow_enabled is required')
   nextcfg['overflow_enabled']=options['overflow_enabled']
  else:
   previous=json.loads((ROOT/'previous.json').read_text());nextcfg={**cfg,**previous}
  nextcfg.update(revision=cfg['revision']+1,updated_at=time.time());atomic(ROOT/'previous.json',cfg);atomic(ROOT/'config.json',nextcfg);record(event='config',action=action,revision=nextcfg['revision']);return status()
if __name__=='__main__':
 import sys
 try:
  req=json.load(sys.stdin);action=req.get('action','status')
  if action=='status':result=status()
  elif action=='test':result=canary((req.get('options') or {}).get('model','glm'))
  elif action=='catalog':result=catalog(True)
  else:result=update(action,req.get('revision'),req.get('options'))
  print(json.dumps({'ok':True,'result':result}))
 except Exception as e:print(json.dumps({'ok':False,'error':str(e) if isinstance(e,ValueError) else type(e).__name__}));sys.exit(1)
