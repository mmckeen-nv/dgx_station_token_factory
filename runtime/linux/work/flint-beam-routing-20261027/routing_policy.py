"""Pinned Switchyard Stage decision over complete native tool history."""
import asyncio,json,sys,threading,time,urllib.request,hashlib
from pathlib import Path
from classifier_metrics import record as record_classifier
SITE=Path('__DGX_LINUX_HOME__/work/flint-beam-routing-20261027/switchyard-venv/lib/python3.12/site-packages')
if SITE.exists():sys.path.insert(0,str(SITE))

def blocks(content):
 if content is None:return []
 if isinstance(content,str):return [{'type':'text','text':content}]
 return [{'type':'text','text':x.get('text','') if isinstance(x,dict) else str(x)} for x in content]
def normalize(data):
 out=[]
 for m in data.get('messages',[]):
  role=m.get('role','user');content=blocks(m.get('content'))
  if role=='tool':content=[{'type':'tool_result','tool_call_id':m.get('tool_call_id',''),'content':content,'is_error':m.get('is_error')}]
  else:
   for t in m.get('tool_calls') or []:
    f=t.get('function',{});a=f.get('arguments','{}')
    try:a=json.loads(a) if isinstance(a,str) else a
    except ValueError:a={'unparsed':a}
    content.append({'type':'tool_call','id':t.get('id',''),'name':f.get('name',''),'arguments':a})
  out.append({'role':role,'content':content})
 return {'model':'swarm-auto-128k','messages':out}
# One inexpensive local judge at a time. Calls are bounded and optional; failure
# preserves efficient-first stage routing, never blocks inference availability.
_judge_gate=threading.BoundedSemaphore(1)
_judge_cache={};_judge_cache_lock=threading.Lock()
def difficulty_settings():
 try:
  cfg=json.loads((Path('__DGX_LINUX_HOME__/work/flint-beam-routing-20261027/routing-config.json')).read_text())
 except (OSError,ValueError):
  cfg={}
 return cfg

def _judge_payload(request, cfg=None):
 cfg=cfg or difficulty_settings()
 messages=[]
 for message in request.get('instructions',[])+request.get('messages',[]):
  text='\n'.join(x.get('text','') for x in message.get('content') or [] if x.get('type')=='text')
  if len(text)>12000:text=text[:4000]+'\n[Middle omitted for routing classification only]\n'+text[-8000:]
  messages.append({'role':message.get('role','user'),'content':text})
 messages.insert(0,{'role':'system','content':'For the routing verdict only: keep crux under 12 words. Emit the required JSON fields concisely; no prose outside JSON.'})
 # Native ATEM uses assistant-to-user continuation for a concise JSON verdict.
 # Global json_object decoding conflicts with the model's channel framing.
 messages.append({'role':'assistant','content':'{'})
 return {'model':'flint-nvfp4','messages':messages,'max_tokens':max(128,min(384,int(cfg.get('difficulty_classifier_max_output_tokens',192)))),'temperature':0,
         'add_generation_prompt':False,'continue_final_message':True,'chat_template_kwargs':{'reasoning_strength':'low'},'stream':False}

def _judge_http(request):
 cfg=difficulty_settings();body=_judge_payload(request,cfg)
 timeout=max(2,min(12,float(cfg.get('difficulty_classifier_timeout_seconds',6))))
 started=time.perf_counter();usage=None;outcome='request_error'
 try:
  with urllib.request.urlopen(urllib.request.Request('http://__DGX_LOOPBACK__:8007/v1/chat/completions',json.dumps(body).encode(),headers={'Content-Type':'application/json'}),timeout=timeout) as h:
   obj=json.loads(h.read(65536))
  usage=obj.get('usage')
  outcome='invalid_response'
  choice=obj['choices'][0]
  if choice.get('finish_reason')!='stop':raise ValueError('Incomplete routing verdict')
  verdict='{'+(choice['message'].get('content') or '')
  if not isinstance(json.loads(verdict),dict):raise ValueError('Routing verdict must be an object')
  # Switchyard independently validates the verdict and applies its threshold.
  outcome='response_ok'
  return verdict
 except TimeoutError:
  outcome='timeout';raise
 except urllib.error.URLError as exc:
  if isinstance(exc.reason,TimeoutError):outcome='timeout'
  raise
 finally:
  record_classifier(outcome,time.perf_counter()-started,usage)

async def _choose(data,session):
 from switchyard.libsy import algorithms,Step,LlmFallback,TaskClassifierConfig,LlmResponse
 cfg=difficulty_settings();enabled=bool(cfg.get('difficulty_classifier_enabled',False))
 classifier=LlmFallback(config=TaskClassifierConfig(base_threshold=.5,threshold_step=.1,max_output_tokens=384,response_format_type='json_object')) if enabled else None
 algorithm=algorithms.stage_router(picker='efficient_first',confidence_threshold=.5,recent_window=3,classifier=classifier)
 models={'efficient':['flint'],'capable':['beam'],'judge':['flint'],'any':['flint','beam']}
 judge_state=None
 async for step in algorithm.run_stream(normalize(data),models,headers={'x-switchyard-session-id':session}):
  if isinstance(step,Step.CallModel):
   call=step.call
   # Hash the classifier's bounded input; never persist task contents or verdict prose.
   key=hashlib.sha256(json.dumps(call.request,sort_keys=True).encode()).hexdigest()
   with _judge_cache_lock:
    old=_judge_cache.get((session,key))
   async def response():
    nonlocal judge_state
    if old and time.time()-old[0]<600:
     text=old[1];judge_state='cached'
     record_classifier('cached')
    elif not _judge_gate.acquire(False):
     record_classifier('busy')
     judge_state='busy-fallback';raise RuntimeError('Difficulty judge busy; efficient-first fallback')
    else:
     try:
      text=await asyncio.to_thread(_judge_http,call.request);judge_state='live'
      with _judge_cache_lock:
       if len(_judge_cache)>512:_judge_cache.clear()
       _judge_cache[(session,key)]=(time.time(),text)
     except Exception:
      judge_state='unavailable-fallback';raise
     finally:_judge_gate.release()
    return LlmResponse.Agg({'model':'flint','outputs':[{'role':'assistant','content':[{'type':'text','text':text}],'stop_reason':'end_turn'}]})
   try:
    value=await response()
    resolved=call.respond(value)
    if hasattr(resolved,'__await__'):await resolved
   except Exception as e:
    resolved=call.fail(e)
    if hasattr(resolved,'__await__'):await resolved
  elif isinstance(step,Step.Done):
   meta=step.outcome.metadata
   return {'target':step.outcome.selected_model_ids[0],'algorithm':getattr(meta,'algorithm','stage_router'),'evidence':getattr(meta,'evidence',None),'judge_state':judge_state}
  else:raise RuntimeError('Unknown Switchyard step')
 raise RuntimeError('Switchyard returned no routing decision')
def choose(data,session):return asyncio.run(_choose(data,session))

def task_profile(data):
 from context_budget import has_images
 if has_images(data):return 'vision'
 # Only the latest user instruction and declared tool names inform preferences;
 # historical assistant prose cannot pin all future requests to one cloud model.
 messages=[m for m in data.get('messages',[]) if m.get('role')=='user']
 content=(messages[-1].get('content') if messages else '') or ''
 if isinstance(content,list):content=' '.join(x.get('text','') for x in content if isinstance(x,dict) and x.get('type')=='text')
 text=str(content)[-16000:].lower()
 if any(x in text for x in ('code','debug','implement','repository','unit test','python','javascript','typescript','compile')):return 'coding'
 if any(x in text for x in ('prove','theorem','equation','mathemat','physics','chemistry','scientific','reason step','optimiz')):return 'reasoning'
 if any(x in text for x in ('extract','summar','classify','format','translate','rewrite')):return 'extraction'
 return 'general'

async def _choose_external(data,session,targets,weights):
 from switchyard.libsy import algorithms,Step
 profile=task_profile(data)
 preferences={
  'vision':['kimi','glm','glm_flash'],
  'coding':['glm','deepseek','kimi','glm_flash','nemotron'],
  'reasoning':['deepseek','nemotron','glm','kimi','glm_flash'],
  'extraction':['glm_flash','kimi','glm','nemotron','deepseek'],
  'general':['glm_flash','glm','kimi','nemotron','deepseek']}
 order=preferences[profile];available=dict(zip(targets,weights))
 ranked=sorted(targets,key=lambda key:(order.index(key) if key in order else len(order),-available[key]))
 from private_routes import SITE
 if SITE.get("preset")=="custom":
  ranked=sorted(targets,key=lambda key:-available[key]) if SITE["balance"]=="capacity" else list(targets)
 selected=[]
 # libsy remains the selection authority; each ranked compatible pool contains
 # one target, so no random primary can defeat the workload capability policy.
 for target in ranked:
  async for step in algorithms.random(weights=[1.0]).run_stream(normalize(data),{'any':[target]},headers={'x-switchyard-session-id':session}):
   if isinstance(step,Step.Done):
    choice=list(step.outcome.selected_model_ids)
    if choice!=[target]:raise RuntimeError('Invalid hosted selection')
    selected.extend(choice)
   else:raise RuntimeError('Unexpected hosted judge call')
 if not selected:raise RuntimeError('Missing hosted decision')
 return {'targets':selected,'algorithm':'Switchyard libsy capability/task ranked ('+profile+')','profile':profile}
def choose_external(data,session,targets,weights):return asyncio.run(_choose_external(data,session,targets,weights))
