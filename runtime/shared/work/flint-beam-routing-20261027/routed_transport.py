"""Bounded local Flint -> Beam routing; Switchyard supplies tool-stage decisions."""
import copy,hashlib,io,json,threading,time,urllib.request
from pathlib import Path
from routing_policy import choose
from overview_events import begin as overview_begin,emit as overview_emit
ROOT=Path('__DGX_LINUX_HOME__/work/flint-beam-routing-20261027')
BEAM='reflection/Beam-1.0-501B-A23B-NVFP4';FLINT='flint-nvfp4';BEAM_URL='http://__DGX_LOOPBACK__:8005';FLINT_URL='http://__DGX_LOOPBACK__:8007'
lock=threading.RLock();active=0;reserved=0;latched={};recovery_holds={};local_episodes={};cooldown_until=0

def config():
 try:
  value=json.loads((ROOT/'routing-config.json').read_text())
  if not isinstance(value,dict) or type(value.get('enabled')) is not bool:return {'enabled':False}
  try:external=json.loads((ROOT/'private-routing/config.json').read_text()).get('enabled') is True
  except (OSError,ValueError,AttributeError):external=False
  value['external_inference_enabled']=external
  value['routing_mode']='difficulty' if external else 'muse-first-escalation'
  return value
 except (OSError,ValueError):return {'enabled':False}
def routing_status():
 cfg=config()
 with lock:return {'enabled':cfg.get('enabled',False),'algorithm':'Muse first; Beam on observed failure; retry Muse after recovery' if cfg.get('routing_mode')=='muse-first-escalation' else 'Switchyard Stage efficient_first + local difficulty classifier' if cfg.get('difficulty_classifier_enabled') else 'Switchyard Stage efficient_first','routing_mode':cfg.get('routing_mode'),'difficulty_classifier_enabled':bool(cfg.get('difficulty_classifier_enabled')) and cfg.get('external_inference_enabled',False),'workers':cfg.get('workers',[]),'flint_active':active,'flint_reserved_tokens':reserved,'flint_context_limit':cfg.get('flint_context_limit',32768),'flint_max_concurrency':cfg.get('flint_max_concurrency',4),'beam_context_limit':131072,'beam_max_concurrency':cfg.get('beam_max_concurrency',32),'flint_token_budget':cfg.get('flint_token_budget',49152),'latched_cases':len(latched),'beam_recovery_holds':sum(x['remaining']>0 for x in recovery_holds.values()),'flint_cooldown_seconds':max(0,round(cooldown_until-time.time())),'shared_gpu_floor_mib':max(8192,int(cfg.get('shared_gpu_floor_mib',8192))) if cfg.get('enabled') else 16384}
def log(w,target,reason,**kw):
 row={'at':time.time(),'worker':w['id'],'task':w.get('task'),'selected_model':target,'reason':reason,**kw}
 with lock:
  with (ROOT/'routing-events.jsonl').open('a') as f:f.write(json.dumps(row)+'\n')
def decision_log(w,result):
 evidence=result.get('evidence') or {}
 evidence={k:v for k,v in evidence.items() if k in ('source','confidence','score','threshold','override_reason','reason_code')} if isinstance(evidence,dict) else {}
 row={'at':time.time(),'worker':w['id'],'task':w.get('task'),'selected_tier':result['target'],'evidence':evidence}
 with lock:
  with (ROOT/'routing-decisions.jsonl').open('a') as f:f.write(json.dumps(row)+'\n')
def key(w):return (w['id'],w.get('task'))
def latch(w,reason):
 with lock:
  record={'task':w.get('task'),'reason':reason,'episode_id':time.monotonic_ns()}
  # A failed stream warrants fallback, not a permanent task-wide exclusion.
  # Independent acceptance failures retain their existing hard escalation.
  if reason.startswith('stream-failure:'):
   record.update(remaining=2,expires_at=time.time()+120)
  latched[w['id']]=record
def verified_failure(w):
 # The controller owns this in-memory counter; agent-writable files are not evidence.
 return w.get('case_failures',0)>=2

def latest_tool_failure(data):
 # Inspect only the latest tool-result batch, never quoted history or tool source.
 failures=[]
 for message in reversed(data.get('messages',[])):
  if message.get('role')!='tool':break
  failed=message.get('is_error') is True
  content=message.get('content')
  if isinstance(content,str):
   try:
    payload=json.loads(content)
    if isinstance(payload,dict):failed=failed or bool(payload.get('error')) or payload.get('status') in ('error','failed')
   except (ValueError,TypeError):pass
  if failed:failures.append(message)
 return hashlib.sha256(json.dumps(failures,sort_keys=True).encode()).hexdigest() if failures else None

def local_escalation_decision(w,data,beam_tokens,cfg):
 output=min(int(data.get('max_tokens') or 32768),cfg.get('flint_output_tokens',8192))
 if beam_tokens+output>cfg.get('flint_context_limit',32768):return 'beam','long-context'
 if time.time()<cooldown_until:return 'beam','flint-cooldown'
 task=w.get('task');failure_count=max(0,int(w.get('case_failures',0)));tool_failure=latest_tool_failure(data)
 with lock:
  state=local_episodes.get(w['id'])
  if not state or state['task']!=task:
   state={'task':task,'failures':0,'tool_failure':None,'stream_episode':None};local_episodes[w['id']]=state
  old=latched.get(w['id'])
  # A broken stream needs one Beam retry. Invalid complete responses already
  # escalated within open_request, so they must not pin subsequent requests.
  if old and old['task']==task and old['reason'].startswith('stream-failure:') and state['stream_episode']!=old.get('episode_id'):
   state['stream_episode']=old.get('episode_id');return 'beam','muse-stream-recovery'
  if failure_count<state['failures']:state['failures']=failure_count
  if failure_count>=2 and failure_count>state['failures']:
   state['failures']=failure_count;return 'beam','independent-check-failures'
  state['failures']=failure_count
  if tool_failure and tool_failure!=state['tool_failure']:
   state['tool_failure']=tool_failure;return 'beam','muse-tool-failure-escalation'
 return 'flint','muse-first-escalation-mode'

def decision(w,data,beam_tokens,cfg):
 if not cfg.get('enabled'):return 'beam','disabled'
 ids=cfg.get('workers',[])
 if ids!='*' and w['id'] not in ids:return 'beam','outside-canary'
 if cfg.get('routing_mode')=='muse-first-escalation':return local_escalation_decision(w,data,beam_tokens,cfg)
 with lock:
  old=latched.get(w['id'])
  if old and old['task']==w.get('task'):
   transient=old['reason'].startswith('stream-failure:')
   if not transient:return 'beam','latched:'+old['reason']
   if old.get('remaining',0)>0 and time.time()<old.get('expires_at',0):
    old['remaining']-=1
    return 'beam','latched:'+old['reason']
  if old:latched.pop(w['id'],None)
 with lock:
  hold=recovery_holds.get(w['id'])
  if hold and hold['task']!=w.get('task'):recovery_holds.pop(w['id'],None)
 if verified_failure(w):latch(w,'independent-check-failures');return 'beam','independent-check-failures'
 for m in data.get('messages',[]):
  if isinstance(m.get('content'),list) and any(not isinstance(x,dict) or x.get('type')!='text' for x in m['content']):return 'beam','nontext-content'
 output=min(int(data.get('max_tokens') or 32768),cfg.get('flint_output_tokens',8192))
 if beam_tokens+output>cfg.get('flint_context_limit',32768):return 'beam','long-context'
 if time.time()<cooldown_until:return 'beam','flint-cooldown'
 with lock:
  hold=recovery_holds.get(w['id'])
  if hold and hold['remaining']>0:
   hold['remaining']-=1
   return 'beam','switchyard-recovery-hold'
 try:s=choose(data,w['id']+':'+str(w.get('task')))
 except Exception as e:return 'beam','router-error:'+type(e).__name__
 decision_log(w,s)
 evidence=s.get('evidence') or {}
 source=evidence.get('source','stage_router')
 if source=='llm-classifier':overview_emit(w,'decision',model=s['target'],reason='difficulty-classifier',source=source)
 if s['target']=='beam':
  with lock:recovery_holds[w['id']]={'task':w.get('task'),'remaining':max(0,min(4,int(cfg.get('switchyard_beam_hold_requests',2))))}
  return 'beam','switchyard-difficulty' if source=='llm-classifier' else 'switchyard-recovery'
 return 'flint','switchyard-efficient-first'

class BufferedResponse:
 def __init__(self,raw,stream,model,reason):
  self.raw=raw;self.status=200;self.headers={'Content-Type':'text/event-stream' if stream else 'application/json'};self.selected_model=model;self.route_reason=reason
 def __enter__(self):return self
 def __exit__(self,*a):pass
 def read(self):return self.raw
 def __iter__(self):return iter(self.raw.splitlines(keepends=True))

class StreamingResponse:
 """Forward deltas immediately; validate before releasing the terminal frame.

 After the HTTP response has been committed we must never splice in a Beam
 replacement. Latch failures to Beam for the next request instead.
 """
 def __init__(self,upstream,w,candidate,reason,count,start,deadline,amount):
  self.upstream=upstream;self.w=w;self.candidate=candidate;self.route_reason=reason
  self.count=count;self.start=start;self.deadline=deadline;self.amount=amount
  self.status=upstream.status;self.headers=upstream.headers;self.selected_model=FLINT
  self.closed=False;self.finished=False
 def __enter__(self):return self
 def __exit__(self,*args):self.close()
 def close(self):
  global active,reserved
  if self.closed:return
  self.closed=True
  try:self.upstream.close()
  finally:
   with lock:active-=1;reserved-=self.amount
 def __iter__(self):
  chunks=[];terminal=[];holding=False;usage=None
  try:
   for line in self.upstream:
    if time.monotonic()>self.deadline:raise TimeoutError('Flint stream exceeded absolute deadline')
    chunks.append(line)
    if line.startswith(b'data: '):
     if line.strip()==b'data: [DONE]':holding=True
     else:
      obj=json.loads(line[6:])
      if obj.get('error'):raise RuntimeError('Flint stream returned an error')
      if any(c.get('finish_reason') for c in obj.get('choices',[])):holding=True
    if holding:terminal.append(line)
    else:yield line
   message,finish,usage=parse(b''.join(chunks),True)
   valid,reason=valid_response(self.candidate,message,finish)
   if not valid:raise ValueError('Flint stream validation: '+reason)
   log(self.w,FLINT,self.route_reason,seconds=time.monotonic()-self.start,usage=usage,input_tokens=self.count,output_allowance=self.candidate['max_tokens'],delivery='realtime')
   self.finished=True
   yield from terminal
  except Exception as error:
   overview_emit(self.w,'escalation',source_model='flint',reason='stream-failure:'+type(error).__name__,source='response-validation')
   latch(self.w,'stream-failure:'+type(error).__name__)
   log(self.w,FLINT,'stream-failure:'+type(error).__name__,seconds=time.monotonic()-self.start,usage=usage,delivery='realtime',ok=False,error_detail=str(error)[:240])
   raise
  finally:self.close()

def parse(raw,stream):
 if not stream:
  obj=json.loads(raw);c=obj['choices'][0];return c['message'],c.get('finish_reason'),obj.get('usage')
 content=[];reasoning=[];calls={};finish=None;usage=None
 for line in raw.splitlines():
  if not line.startswith(b'data: ') or line.strip()==b'data: [DONE]':continue
  obj=json.loads(line[6:])
  if obj.get('usage'):usage=obj['usage']
  for c in obj.get('choices',[]):
   d=c.get('delta',{})
   if d.get('content'):content.append(d['content'])
   if d.get('reasoning_content') or d.get('reasoning'):reasoning.append(d.get('reasoning_content') or d.get('reasoning'))
   for t in d.get('tool_calls') or []:
    x=calls.setdefault(t.get('index',0),{'id':'','type':'function','function':{'name':'','arguments':''}})
    if t.get('id'):x['id']=t['id']
    f=t.get('function',{});x['function']['name']+=f.get('name','');x['function']['arguments']+=f.get('arguments','')
   if c.get('finish_reason'):finish=c['finish_reason']
 return {'role':'assistant','content':''.join(content),'reasoning_content':''.join(reasoning),'tool_calls':[calls[k] for k in sorted(calls)]},finish,usage

def valid_response(data,message,finish):
 if finish=='length':return False,'output-cutoff'
 if finish not in ('stop','tool_calls'):return False,'unexpected-finish'
 allowed={x['function']['name']:x['function'] for x in data.get('tools',[]) if x.get('type')=='function'}
 calls=message.get('tool_calls') or []
 try:
  from jsonschema import Draft202012Validator
  for c in calls:
   f=c['function'];definition=allowed.get(f['name'])
   if not definition or not c.get('id'):return False,'unknown-or-unidentified-tool'
   args=json.loads(f['arguments']);Draft202012Validator(definition.get('parameters',{})).validate(args)
  if not calls and not message.get('content'):return False,'no-final-content'
  rf=data.get('response_format') or {}
  if rf.get('type') in ('json_object','json_schema'):
   value=json.loads(message.get('content') or '')
   if rf.get('type')=='json_schema':Draft202012Validator(rf['json_schema']['schema']).validate(value)
 except Exception as e:return False,'invalid-tool-or-json:'+type(e).__name__
 if data.get('tool_choice')=='required' and not calls:return False,'required-tool-missing'
 choice=data.get('tool_choice')
 if choice=='none' and calls:return False,'tool-forbidden'
 if isinstance(choice,dict) and choice.get('type')=='function':
  expected=choice.get('function',{}).get('name')
  if not calls or any(c['function']['name']!=expected for c in calls):return False,'forced-tool-mismatch'
 return True,'valid'

beam_latches={};beam_unavailable={}
def beam_escalation(w):
 with lock:
  prior=beam_latches.get(w['id'])
  if prior and prior['task']!=w.get('task'):beam_latches.pop(w['id'],None);prior=None
  if prior:return prior['reason']
 if w.get('beam_validation_task')==w.get('task') and w.get('beam_validation_failures',0)>=2:return 'host-validation-failures'
 return None
def latch_beam(w,reason):
 with lock:beam_latches[w['id']]={'task':w.get('task'),'reason':reason}
def hosted_open(w,data,reason,telemetry=None,**kw):
 from private_routes import try_open
 h=try_open(w,data,reason,telemetry)
 if h is not None:log(w,h.selected_model,h.route_reason,**kw)
 return h
class BeamStream:
 """Validate the local capable tier without ever replacing an already-started stream."""
 def __init__(self,h,w,data,reason):
  self.h=h;self.w=w;self.data=data;self.status=h.status;self.headers=h.headers;self.selected_model=BEAM;self.route_reason=reason;self.closed=False
 def __enter__(self):return self
 def __exit__(self,*args):self.close()
 def close(self):
  if not self.closed:self.closed=True;self.h.close()
 def __iter__(self):
  chunks=[];terminal=[];holding=False
  try:
   for line in self.h:
    chunks.append(line)
    if line.startswith(b'data: '):
     if line.strip()==b'data: [DONE]':holding=True
     else:
      obj=json.loads(line[6:])
      if obj.get('error'):raise RuntimeError('Beam stream error')
      if any(c.get('finish_reason') for c in obj.get('choices',[])):holding=True
    if holding:terminal.append(line)
    else:yield line
   message,finish,usage=parse(b''.join(chunks),True);valid,why=valid_response(self.data,message,finish)
   if not valid:
    overview_emit(self.w,'escalation',source_model='beam',reason='response:'+why,source='response-validation');latch_beam(self.w,'response:'+why);log(self.w,BEAM,'beam-response-escalation:'+why,ok=False);raise ValueError('Beam response validation failed')
   yield from terminal
  except (OSError,RuntimeError) as e:
   with lock:beam_unavailable[self.w['id']]={'task':self.w.get('task'),'until':time.time()+30}
   raise
  except (ValueError,KeyError,TypeError) as e:
   if not beam_escalation(self.w):
    overview_emit(self.w,'escalation',source_model='beam',reason='response-format',source='response-validation');latch_beam(self.w,'response-format');log(self.w,BEAM,'beam-response-escalation:response-format',ok=False)
   raise
  finally:self.close()
def beam_open(w,data,reason,telemetry=None,**kw):
 from private_routes import local_pressure
 # Quality history does not bypass a fresh, available local Beam attempt.
 # Overload may skip execution at the busy tier; it is not a quality escalation.
 if local_pressure().get('busy'):
  h=hosted_open(w,data,'local-overload:'+reason,telemetry,**kw)
  if h is not None:return h
 body=copy.deepcopy(data);body['model']=BEAM
 overview_emit(w,'route',model='beam',reason=reason)
 if telemetry is not None:telemetry.selected('beam')
 try:h=urllib.request.urlopen(urllib.request.Request(BEAM_URL+'/v1/chat/completions',json.dumps(body).encode(),headers={'Content-Type':'application/json'}),timeout=600)
 except Exception as e:
  hosted=hosted_open(w,data,'beam-unavailable:'+type(e).__name__,telemetry,**kw)
  if hosted is not None:return hosted
  raise
 h.selected_model=BEAM;h.route_reason=reason;log(w,BEAM,reason,**kw)
 if body.get('stream'):return BeamStream(h,w,body,reason)
 with h:raw=h.read()
 try:
  message,finish,usage=parse(raw,False);valid,why=valid_response(body,message,finish)
 except (ValueError,KeyError,TypeError):valid=False;why='response-format'
 if not valid:
  overview_emit(w,'escalation',source_model='beam',reason='response:'+why,source='response-validation');latch_beam(w,'response:'+why);log(w,BEAM,'beam-response-escalation:'+why,ok=False)
  hosted=hosted_open(w,data,'beam-quality-escalation:response:'+why,telemetry,**kw)
  if hosted is not None:return hosted
  raise ValueError('Beam validation failed and external escalation unavailable')
 return BufferedResponse(raw,False,BEAM,reason)

def muse_payload(data,cfg):
 candidate=copy.deepcopy(data);effort=candidate.pop('reasoning_effort',None)
 candidate.update(model=FLINT,max_tokens=min(int(data.get('max_tokens') or 32768),cfg.get('flint_output_tokens',8192)),temperature=1.0,top_p=.95,top_k=20)
 kwargs=dict(candidate.get('chat_template_kwargs') or {})
 kwargs.setdefault('reasoning_strength',effort if effort in ('low','medium','high') else cfg.get('flint_reasoning_strength','low'))
 candidate['chat_template_kwargs']=kwargs
 return candidate

def open_request(w,data,beam_tokens,telemetry=None):
 global active,reserved,cooldown_until
 from swarm_pacing import pace
 from pathlib import Path
 pace(w['id'],Path(__file__).resolve().parent,0.12)
 overview_begin(w)
 cfg=config()
 from context_budget import text_only,ContextBudgetError
 from private_routes import SITE
 if cfg.get("enabled") and SITE.get("policy")=="provider-first":
  h=hosted_open(w,data,"site-provider-first",telemetry)
  if h is not None:return h
 if not text_only(data):
  if not cfg.get('enabled'):raise ContextBudgetError('Local engines are text-only; enable a verified hosted vision route')
  overview_emit(w,'decision',reason='local-modality-unavailable:vision',source='capability-policy')
  h=hosted_open(w,data,'local-modality-unavailable:vision',telemetry)
  if h is not None:return h
  raise ContextBudgetError('No enabled verified vision endpoint has compatible context/capacity')
 if not cfg.get('enabled'):
  if getattr(beam_tokens,'local_tokenizer','beam')!='beam':raise ContextBudgetError('Switchyard disabled; Beam admission requires its own tokenizer')
  if beam_tokens+int(data.get('max_tokens') or 32768)>131072:
   from context_budget import ContextBudgetError
   raise ContextBudgetError('Switchyard disabled; Beam context is 128K. Compact history.')
  body=copy.deepcopy(data);body['model']=BEAM
  overview_emit(w,'route',model='beam',reason='switchyard-disabled-direct-beam')
  if telemetry is not None:telemetry.selected('beam')
  h=urllib.request.urlopen(urllib.request.Request(BEAM_URL+'/v1/chat/completions',json.dumps(body).encode(),headers={'Content-Type':'application/json'}),timeout=600)
  h.selected_model=BEAM;h.route_reason='switchyard-disabled-direct-beam';return h
 if beam_tokens+int(data.get('max_tokens') or 32768)>131072:
  h=hosted_open(w,data,'local-context-overflow:128k',telemetry)
  if h is not None:return h
  from context_budget import ContextBudgetError
  raise ContextBudgetError('Compatible hosted context unavailable or full; retain history and retry or compact. Never sent to local128K models.')
 # Operator assignment is scoped to one worker and re-read for every request.
 # Never silently route a pinned factory turn back to the efficient model.
 overrides=cfg.get('worker_model_overrides',{})
 if isinstance(overrides,dict) and overrides.get(w['id'])=='beam':
  if getattr(beam_tokens,'local_tokenizer','beam')!='beam':raise ContextBudgetError('Assigned Beam requires Beam tokenizer admission; preserve history and retry')
  return beam_open(w,data,'operator-worker-assignment',telemetry=telemetry)
 target,why=decision(w,data,beam_tokens,cfg)
 flint_only_count=getattr(beam_tokens,'local_tokenizer','beam')=='flint'
 if flint_only_count:target,why='flint','local-first-beam-tokenizer-unavailable'
 if target!='flint':
  from private_routes import local_pressure
  if why not in ('switchyard-difficulty','independent-check-failures','switchyard-recovery','switchyard-recovery-hold','muse-stream-recovery','muse-tool-failure-escalation') and not why.startswith('latched:') and local_pressure().get('busy') and beam_tokens+min(int(data.get('max_tokens') or 32768),cfg.get('flint_output_tokens',8192))<=cfg.get('flint_context_limit',32768):
   target,why='flint','local-first-beam-busy'
 if target!='flint':
  if why in ('independent-check-failures','switchyard-recovery','muse-stream-recovery','muse-tool-failure-escalation') and w.get('selected_model') in (FLINT,BEAM):overview_emit(w,'escalation',source_model='flint' if w['selected_model']==FLINT else 'beam',reason=why,source='validation-policy')
  return beam_open(w,data,why,telemetry=telemetry)
 candidate=muse_payload(data,cfg)
 amount=0;acquired=False;start=time.monotonic();usage=None;fallback=None;response=None
 try:
  token_data={'model':FLINT,'messages':candidate['messages'],'tools':candidate.get('tools',[]),'add_generation_prompt':True}
  if candidate.get('chat_template_kwargs'):token_data['chat_template_kwargs']=candidate['chat_template_kwargs']
  with urllib.request.urlopen(urllib.request.Request(FLINT_URL+'/tokenize',json.dumps(token_data).encode(),headers={'Content-Type':'application/json'}),timeout=10) as h:count=json.load(h)['count']
  amount=count+candidate['max_tokens']+int(cfg.get('flint_template_safety_tokens',256))
  if amount>cfg.get('flint_context_limit',32768):fallback='flint-tokenizer-context-guard'
  else:
   with lock:
    if active<cfg.get('flint_max_concurrency',4) and reserved+amount<=cfg.get('flint_token_budget',65536):active+=1;reserved+=amount;acquired=True
   if not acquired:fallback='flint-busy-spillover'
   else:
    timeout=cfg.get('flint_timeout_seconds',90);deadline=time.monotonic()+timeout
    overview_emit(w,'route',model='flint',reason=why)
    if telemetry is not None:telemetry.selected('flint')
    h=urllib.request.urlopen(urllib.request.Request(FLINT_URL+'/v1/chat/completions',json.dumps(candidate).encode(),headers={'Content-Type':'application/json'}),timeout=timeout)
    if candidate.get('stream'):
     response=StreamingResponse(h,w,candidate,why,count,start,deadline,amount)
     acquired=False # The response owns the reservation until closed.
     return response
    with h:raw=h.read()
    message,finish,usage=parse(raw,bool(candidate.get('stream')));valid,reason=valid_response(candidate,message,finish)
    if valid:
     log(w,FLINT,why,seconds=time.monotonic()-start,usage=usage,input_tokens=count,output_allowance=candidate['max_tokens']);response=BufferedResponse(raw,bool(candidate.get('stream')),FLINT,why)
    else:latch(w,reason);fallback='flint-response-escalation:'+reason
 except Exception as e:
  with lock:cooldown_until=time.time()+30
  fallback='flint-unavailable:'+type(e).__name__
 finally:
  if acquired:
   with lock:active-=1;reserved-=amount
 if response:return response
 if flint_only_count:
  # A Flint token count cannot safely admit the different Beam tokenizer.
  h=hosted_open(w,data,'beam-unavailable:tokenizer:'+str(fallback or 'flint-fallback'),telemetry)
  if h is not None:return h
  raise ContextBudgetError('Flint could not serve this request and Beam tokenizer is unavailable; preserve history and retry')
 if fallback and fallback.startswith('flint-response-escalation:'):overview_emit(w,'escalation',source_model='flint',reason=fallback,source='response-validation')
 return beam_open(w,data,fallback or 'flint-fallback',telemetry=telemetry,discarded_flint_usage=usage,flint_seconds=time.monotonic()-start)
