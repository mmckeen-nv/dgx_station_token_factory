"""Bounded local Flint -> Beam routing; Switchyard supplies tool-stage decisions."""
import copy,io,json,threading,time,urllib.request
from pathlib import Path
from routing_policy import choose
ROOT=Path('__DGX_LINUX_HOME__/work/flint-beam-routing-20261027')
BEAM='reflection/Beam-1.0-501B-A23B-NVFP4';FLINT='flint-nvfp4';BEAM_URL='http://__DGX_LOOPBACK__:8005';FLINT_URL='http://__DGX_LOOPBACK__:8007'
lock=threading.RLock();active=0;reserved=0;latched={};recovery_holds={};cooldown_until=0

def config():
 try:return json.loads((ROOT/'routing-config.json').read_text())
 except (OSError,ValueError):return {'enabled':False}
def routing_status():
 cfg=config()
 with lock:return {'enabled':cfg.get('enabled',False),'algorithm':'Switchyard 0.3.0 Stage efficient_first','workers':cfg.get('workers',[]),'flint_active':active,'flint_reserved_tokens':reserved,'flint_context_limit':cfg.get('flint_context_limit',32768),'flint_max_concurrency':cfg.get('flint_max_concurrency',4),'beam_context_limit':131072,'beam_max_concurrency':cfg.get('beam_max_concurrency',32),'flint_token_budget':cfg.get('flint_token_budget',49152),'latched_cases':len(latched),'beam_recovery_holds':sum(x['remaining']>0 for x in recovery_holds.values()),'flint_cooldown_seconds':max(0,round(cooldown_until-time.time())),'shared_gpu_floor_mib':max(10240,int(cfg.get('shared_gpu_floor_mib',12288))) if cfg.get('enabled') else 16384}
def log(w,target,reason,**kw):
 row={'at':time.time(),'worker':w['id'],'task':w.get('task'),'selected_model':target,'reason':reason,**kw}
 with lock:
  with (ROOT/'routing-events.jsonl').open('a') as f:f.write(json.dumps(row)+'\n')
def decision_log(w,result):
 evidence=result.get('evidence') or {}
 evidence={k:v for k,v in evidence.items() if k in ('source','confidence','threshold','override_reason')} if isinstance(evidence,dict) else {}
 row={'at':time.time(),'worker':w['id'],'task':w.get('task'),'selected_tier':result['target'],'evidence':evidence}
 with lock:
  with (ROOT/'routing-decisions.jsonl').open('a') as f:f.write(json.dumps(row)+'\n')
def key(w):return (w['id'],w.get('task'))
def latch(w,reason):
 with lock:latched[w['id']]={'task':w.get('task'),'reason':reason}
def verified_failure(w):
 # The controller owns this in-memory counter; agent-writable files are not evidence.
 return w.get('case_failures',0)>=2

def decision(w,data,beam_tokens,cfg):
 if not cfg.get('enabled'):return 'beam','disabled'
 ids=cfg.get('workers',[])
 if ids!='*' and w['id'] not in ids:return 'beam','outside-canary'
 with lock:
  old=latched.get(w['id'])
  if old and old['task']==w.get('task'):return 'beam','latched:'+old['reason']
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
 if s['target']=='beam':
  with lock:recovery_holds[w['id']]={'task':w.get('task'),'remaining':max(0,min(4,int(cfg.get('switchyard_beam_hold_requests',2))))}
  return 'beam','switchyard-recovery'
 return 'flint','switchyard-efficient-first'

class BufferedResponse:
 def __init__(self,raw,stream,model,reason):
  self.raw=raw;self.status=200;self.headers={'Content-Type':'text/event-stream' if stream else 'application/json'};self.selected_model=model;self.route_reason=reason
 def __enter__(self):return self
 def __exit__(self,*a):pass
 def read(self):return self.raw
 def __iter__(self):return iter(self.raw.splitlines(keepends=True))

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

def beam_open(w,data,reason,telemetry=None,**kw):
 body=copy.deepcopy(data);body['model']=BEAM
 if telemetry is not None:telemetry.selected('beam')
 h=urllib.request.urlopen(urllib.request.Request(BEAM_URL+'/v1/chat/completions',json.dumps(body).encode(),headers={'Content-Type':'application/json'}),timeout=600)
 h.selected_model=BEAM;h.route_reason=reason;log(w,BEAM,reason,**kw);return h

def open_request(w,data,beam_tokens,telemetry=None):
 global active,reserved,cooldown_until
 cfg=config();target,why=decision(w,data,beam_tokens,cfg)
 if target!='flint':return beam_open(w,data,why,telemetry=telemetry)
 candidate=copy.deepcopy(data);candidate.pop('reasoning_effort',None);candidate.update(model=FLINT,max_tokens=min(int(data.get('max_tokens') or 32768),cfg.get('flint_output_tokens',8192)),temperature=1.0,top_p=.95,top_k=20)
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
    if telemetry is not None:telemetry.selected('flint')
    with urllib.request.urlopen(urllib.request.Request(FLINT_URL+'/v1/chat/completions',json.dumps(candidate).encode(),headers={'Content-Type':'application/json'}),timeout=timeout) as h:
     if candidate.get('stream'):
      chunks=[]
      for line in h:
       if time.monotonic()>deadline:raise TimeoutError('Flint response exceeded absolute deadline')
       chunks.append(line)
      raw=b''.join(chunks)
     else:raw=h.read()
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
 return beam_open(w,data,fallback or 'flint-fallback',telemetry=telemetry,discarded_flint_usage=usage,flint_seconds=time.monotonic()-start)
