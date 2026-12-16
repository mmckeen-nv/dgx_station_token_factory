"""Switchyard Stage quality routing plus measured admission/latency policy.
Stage is upstream libsy; live performance scoring is this deployment's extension.
"""
import asyncio,json,math,sys,time,threading,urllib.request,urllib.error,uuid
from pathlib import Path
sys.path.insert(0,'__DGX_OPT_ROOT__/router-venv/lib/python3.12/site-packages')
sys.path.insert(0,'__DGX_SERVICE_ROOT__')
from switchyard.libsy import algorithms,Step
from local_telemetry import events
R=Path('__DGX_SERVICE_ROOT__')
GLM='glm-5.3-flash-nvfp4';QWEN='qwen3.8-27b-nvfp4'
PORTS={GLM:18110,QWEN:18112};SLOTS={GLM:32,QWEN:8}
lock=threading.Lock();cache={};stamp=0;sessions={}
admission_lock=threading.Lock()
admissions={}
def release_admission(ticket):
 if ticket:
  with admission_lock:admissions.pop(ticket,None)
def recent_events(seconds):
 now=time.time()
 return [r for r in events() if now-seconds<r.get('at',0)<=now]
def local_capacity(model,m,queues):
 # Called under admission_lock. Assigned tickets include queued requests and
 # requests still traversing the Windows Switchyard/HTTP path, not just GPU work.
 v=m[model]
 assigned=sum(target==model for target in admissions.values())
 running=v.get('running',0);waiting=v.get('waiting',0);queued=queues.get(model,0)
 occupied=max(assigned,running+waiting+queued)
 slots=v.get('slots',SLOTS[model]);kv=v.get('kv',0)
 # One request can briefly wait while vLLM takes its next prefill batch.
 # Count a backlog immediately, or one wait across two scheduler samples.
 backlog=waiting>=2 or queued>=2 or (waiting and v.get('sustained_wait'))
 pressure=('unhealthy' if not v.get('healthy') else 'slots' if occupied>=slots else
           'kv' if kv>=.90 else 'queue' if backlog else None)
 return {'assigned':assigned,'running':running,'waiting':waiting,'queued':queued,
         'occupied':occupied,'slots':slots,'kv':kv,
         'pressure':pressure,'available':pressure is None}
def blocks(content):
 if content is None:return []
 if isinstance(content,str):return [{'type':'text','text':content}]
 return [{'type':'text','text':x.get('text','[image input]') if isinstance(x,dict) else str(x)} for x in content]
def normalize(body):
 out=[]
 for m in body.get('messages',[]):
  content=blocks(m.get('content'))
  if m['role']=='tool':content=[{'type':'tool_result','tool_call_id':m.get('tool_call_id',''),'content':content,'is_error':m.get('is_error')}]
  else:
   for t in m.get('tool_calls') or []:
    f=t.get('function',{});a=f.get('arguments','{}')
    try:a=json.loads(a) if isinstance(a,str) else a
    except ValueError:a={'unparsed':a}
    content.append({'type':'tool_call','id':t.get('id',''),'name':f.get('name',''),'arguments':a})
  out.append({'role':m['role'],'content':content})
 return {'model':'station-auto','messages':out}
async def stage(body,session):
 algorithm=algorithms.stage_router(picker='efficient_first',confidence_threshold=.5,recent_window=3)
 async for step in algorithm.run_stream(normalize(body),{'efficient':[QWEN],'capable':[GLM],'any':[QWEN,GLM]},headers={'x-switchyard-session-id':session}):
  if isinstance(step,Step.Done):return step.outcome.selected_model_ids[0],step.outcome.metadata.evidence
 raise RuntimeError('Switchyard Stage did not return a selection')
def metrics():
 global stamp,cache
 with lock:
  if time.monotonic()-stamp<2:return dict(cache)
  try:epoch=json.loads((R/'state/routing-measurement-epoch.json').read_text())['at']
  except (OSError,ValueError,KeyError):epoch=0
  recent=[r for r in recent_events(180) if r['at']>epoch];new={} 
  for model,port in PORTS.items():
   try:
    raw=urllib.request.urlopen(f'http://__DGX_LOOPBACK__:{port}/metrics',timeout=.7).read().decode();v={}
    for l in raw.splitlines():
     if l.startswith('vllm:'):
      k=l.split('{')[0].split(' ')[0]
      try:v[k]=v.get(k,0)+float(l.rsplit(' ',1)[-1])
      except ValueError:pass
    done=[r for r in recent if r['kind']=='complete' and r.get('served_model')==model and r.get('status')==200][-40:]
    avg=lambda key,default:sum(float(r[key]) for r in done if r.get(key) is not None)/max(1,sum(r.get(key) is not None for r in done)) if any(r.get(key) is not None for r in done) else default
    ttft=avg('time_to_first_token_s',1)
    itl=v.get('vllm:inter_token_latency_seconds_sum',.03)/max(1,v.get('vllm:inter_token_latency_seconds_count',1))
    sustained=bool(v.get('vllm:num_requests_waiting',0) and cache.get(model,{}).get('waiting',0))
    new[model]={'healthy':True,'sustained_wait':sustained,'ttft_s':ttft,'service_s':avg('duration_s',10),'itl_s':itl,'running':v.get('vllm:num_requests_running',0),'waiting':v.get('vllm:num_requests_waiting',0),'kv':v.get('vllm:kv_cache_usage_perc',0),'slots':SLOTS[model],'output_tokens':avg('completion_tokens',256)}
   except Exception:new[model]={'healthy':False,'slots':SLOTS[model]}
  cache=new;stamp=time.monotonic();return dict(cache)
def context_fits(body,model):
 # Exact tokenizer check only when serialization could approach the context limit.
 if len(json.dumps(body,ensure_ascii=False).encode())<95000:return True
 query={k:body[k] for k in ('messages','tools') if k in body};query.update(model=model,add_generation_prompt=True)
 try:
  req=urllib.request.Request(f'http://__DGX_LOOPBACK__:{PORTS[model]}/tokenize',data=json.dumps(query).encode(),headers={'Content-Type':'application/json'})
  result=json.loads(urllib.request.urlopen(req,timeout=5).read());return result['count']+min(body.get('max_tokens',body.get('max_completion_tokens',4096)) or 4096,8192)<=int(result.get("max_model_len") or 131072)
 except Exception:return False

def choose(worker,body,queues,reserve=False):
 m=metrics();preferred,evidence=asyncio.run(stage(body,worker));hard=preferred==GLM
 images=any(isinstance(x,dict) and x.get('type') in ('image_url','image') for msg in body.get('messages',[]) for x in (msg.get('content') if isinstance(msg.get('content'),list) else []))
 eligible=[k for k in PORTS if m[k]['healthy'] and (not images or k==GLM) and context_fits(body,k)]
 # A quality escalation must not silently fall back to the weaker model to chase TPS.
 if hard:eligible=[k for k in eligible if k==GLM]
 scores={}
 history=recent_events(300)[-1000:]
 lengths=sorted(r.get('completion_tokens',0) for r in history if r.get('kind')=='complete' and r.get('completion_tokens',0)>0)
 typical=lengths[len(lengths)//2] if lengths else 256
 expected=min(body.get('max_tokens',body.get('max_completion_tokens',512)) or 512,max(64,min(typical,1024)))
 for k in eligible:
  v=m[k];load=(queues.get(k,0)+v['running']+v['waiting'])/v['slots'];score=v['ttft_s']+load*v['service_s']+expected*v['itl_s']+max(0,v['kv']-.85)*100
  if k==preferred:score*=.9
  if sessions.get(worker)==k:score*=.9
  scores[k]=score
 import external_routing as ext
 cfg=ext.load();external=cfg.get('enabled') is True
 site=getattr(ext,'SITE',{})
 provider_first=external and site.get('policy')=='provider-first'
 overflow=external and cfg.get('overflow_enabled') is True
 def admit(selected,reason,capacity):
  # Called with admission_lock held. Reserve before the next worker checks.
  ticket=uuid.uuid4().hex if reserve and selected in PORTS else None
  if ticket:admissions[ticket]=selected
  sessions[worker]=selected
  return selected,{'policy':'switchyard-stage+local-capacity-v4','reason':reason,
   'stage_preferred':preferred,'stage_evidence':evidence,'external_enabled':external,
   'scores_seconds':{k:round(v,3) for k,v in scores.items()},'local_metrics':m,
   'local_capacity':capacity,'qwen_capacity':capacity[QWEN],'admission_id':ticket}
 def local_choice(capacity):
  return next((k for k in (QWEN,GLM) if k in eligible and capacity[k]['available']),None)
 # A long generation estimate is not evidence of local saturation.
 # Keep ordinary calls local without polling hosted models on the fast path.
 with admission_lock:
  capacity={k:local_capacity(k,m,queues) for k in PORTS}
  local=local_choice(capacity)
  if local and not provider_first and not (external and hard):
   return admit(local,'vision' if images else 'difficulty' if hard else 'local-first',capacity)
 if provider_first or (external and hard) or overflow:
   request_bytes=len(json.dumps(body).encode())
   for c in ext.model_status(cfg):
    if not c.get('enabled') or not c.get('available') or c['active']>=c['max_concurrency']:continue
    if images and not c.get('supports_vision'):continue
    ident=c['id'];recent=[r for r in history if r.get('served_model')==ident]
    if any(r['kind']=='end' and r['at']>time.time()-30 for r in recent):continue
    done=[r for r in recent if r['kind']=='complete'][-20:];service=sum(r['duration_s'] for r in done)/len(done) if done else 15
    # Each hosted model has two dispatch threads. Include both in-flight
    # and queued calls so a fast sample does not create a long hidden queue.
    pending=c['active']+queues.get(ident,0)
    if ident=='nvidia/openai/gpt-oss-120b' and pending>=2:continue
    score=service*(1+pending/2)
    # A cloud candidate must fit provider context; do not truncate a request.
    if request_bytes+min(body.get('max_tokens') or 4096,c['max_output_tokens'])>c.get('context_window',131072):continue
    if site.get('preset')=='custom':
     # Negative scores give eligible provider-first routes precedence over local service estimates.
     provider_score=(list(ext.MODELS).index(c['key']) if site['balance']=='priority'
                     else (c['active']+queues.get(ident,0))/max(1,c['max_concurrency']))
     if site['policy']=='provider-first':score=-10000+provider_score
     else:score=provider_score+min((v for k,v in scores.items() if k in PORTS),default=15)*0.8
    scores[ident]=score
 with admission_lock:
  # Other calls can finish during provider lookup. Recheck before spilling.
  capacity={k:local_capacity(k,m,queues) for k in PORTS}
  local=local_choice(capacity)
  hosted=[k for k in scores if k not in PORTS]
  if hosted and (provider_first or hard or (overflow and not local)):
   selected=min(hosted,key=scores.get)
   if hard and not provider_first and local and scores[local]<=scores[selected]:
    return admit(local,'difficulty',capacity)
   reason=('provider-first' if provider_first else 'difficulty' if hard else
           'context' if not eligible and m[GLM]['healthy'] else 'overflow')
   return admit(selected,reason,capacity)
  if local:return admit(local,'difficulty' if hard else 'vision' if images else 'local-first',capacity)
  # Cloud off, rate limited or incompatible. Preserve the strongest eligible
  # local route instead of forcing a request to a disabled secondary model.
  selected=GLM if GLM in eligible or QWEN not in eligible else QWEN
  return admit(selected,'local-queue' if eligible else 'local-health-wait',capacity)
