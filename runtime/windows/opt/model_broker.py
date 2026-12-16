"""Per-worker inference sockets, independent model queues, real streaming receipts."""
import urllib.request
import json,os,socketserver,subprocess,threading,time,queue,sys,uuid
from pathlib import Path
from broker_transport import transport as subprocess
sys.path.insert(0,'__DGX_SERVICE_ROOT__')
import station_relay
from local_telemetry import record
from reply_stream import ReplyStream, generated, prune_stale
R=Path('__DGX_STATE_ROOT__');W=Path('__DGX_SERVICE_ROOT__')
MODELS=('glm-5.3-flash-nvfp4','qwen3.8-27b-nvfp4')
jobs={m:queue.Queue() for m in MODELS};pool_lock=threading.Lock()
class CallerDisconnected(BrokenPipeError):
 pass

def peer_closed(connection):
 import socket
 try:
  return connection.recv(1,socket.MSG_PEEK|socket.MSG_DONTWAIT)==b''
 except BlockingIOError:
  return False
 except OSError:
  return True

class ReplyQueue(queue.Queue):
 def __init__(self,connection):
  super().__init__();self.connection=connection;self.cancelled=threading.Event()
 def is_cancelled(self):
  return self.cancelled.is_set() or peer_closed(self.connection)
 def put(self,item,*a,**kw):
  # Free capacity when inference finishes even if a slow consumer has not read it.
  if item.get('done') or 'body' in item:
   import adaptive_policy
   adaptive_policy.release_admission(getattr(self,'admission_id',None))
  if self.is_cancelled():
   if item.get('sse'):raise CallerDisconnected('Caller disconnected; generation cancelled')
   return
  return queue.Queue.put(self,item,*a,**kw)

def reap_abandoned():
 removed=[]
 for model,pending in list(jobs.items()):
  with pending.mutex:
   keep=[]
   for item in pending.queue:
    if getattr(item[2],'is_cancelled',lambda:False)():removed.append((model,item))
    else:keep.append(item)
   count=len(pending.queue)-len(keep)
   if count:
    pending.queue.clear();pending.queue.extend(keep);pending.unfinished_tasks-=count
    if pending.unfinished_tasks==0:pending.all_tasks_done.notify_all()
    pending.not_full.notify_all()
 for model,item in removed:
  record('cancelled',worker=item[0],served_model=model,reason='caller disconnected before dispatch')
  # Release an old handler still waiting on its pre-repair plain Queue.
  queue.Queue.put(item[2],{'status':499,'body':{'error':{'message':'Caller disconnected'}}})
 return len(removed)

def queue_reaper():
 while True:
  try:reap_abandoned()
  except Exception as e:record('queue_reaper_error',error=str(e))
  time.sleep(2)

def retry_on_local(model,decision,error,sent):
 # Only retry an explicit refusal before any part of the reply reached the
 # caller. GLM must have passed the original health, modality and context checks.
 if sent or model in MODELS or MODELS[0] not in decision.get('scores_seconds',{}):return False
 return (str(error) in ('External inference disabled before dispatch; retry locally',
                        'External model unavailable or disabled','External concurrency limit reached')
         or any(tag in str(error).lower() for tag in ('ratelimiterror','rate limit exceeded','"code":"429"',"'code': '429'")))

def dispatch(model):
 while True:
  worker,body,reply,queued=jobs[model].get();decision=body.pop('_routing_decision',{});rid=uuid.uuid4().hex;start=time.monotonic();first=None;usage={};sent=False;proc=None;lease=None;cloud_key=None;tool_calls={};reasoning=False
  fields=dict(request_id=rid,worker=worker,via_switchyard=True,model=('beam' if model.startswith('qwen') else 'flint') if model in MODELS else model,served_model=model)
  original=dict(body) if model not in MODELS else None
  stream_signal=None
  try:
   if reply.is_cancelled():raise CallerDisconnected('Caller disconnected before dispatch')
   if (W/'state/PAUSE').exists():raise RuntimeError('Workers paused by operator')
   # During a controlled backend restart, retain the owned request rather than return a spurious tool failure.
   port=(18112 if model.startswith('qwen') else 18110) if model in MODELS else None
   deadline=time.monotonic()+1800
   while port is not None:
    if reply.is_cancelled():raise CallerDisconnected('Disconnected during warmup')
    if (W/'state/PAUSE').exists():raise RuntimeError('Workers paused by operator')
    try:
     with urllib.request.urlopen(f'http://__DGX_LOOPBACK__:{port}/health',timeout=2) as response:
      if response.status==200:break
    except Exception:pass
    if time.monotonic()>deadline:raise RuntimeError('Model health deadline exceeded')
    time.sleep(2)
   if model not in MODELS:
    import external_routing as ext
    cfg=ext.load()
    if not cfg.get('enabled'):raise RuntimeError('External inference disabled before dispatch; retry locally')
    info=next((c for c in ext.model_status(cfg) if c['id']==model and c.get('enabled') and c.get('available')),None)
    if not info:raise RuntimeError('External model unavailable or disabled')
    cloud_key=info['key'];lease=ext.reserve(cloud_key,cfg)
    if lease is None:raise RuntimeError('External concurrency limit reached')
    fields['model']=cloud_key
   if model in MODELS:
    # Shape only the locally dispatched payload, including a retry after
    # an explicit hosted refusal. Cloud toggle state is independent.
    from prefix_edits import prepare
    decision['prefix_edits']=prepare(worker,body)
   stream=bool(body.get('stream'));body['model']=model
   requested=body.pop('max_completion_tokens',None) or body.get('max_tokens') or 4096
   body['max_tokens']=min(int(requested),8192);body.setdefault('reasoning_effort','low')
   if model.startswith('qwen'):body['chat_template_kwargs']={**body.get('chat_template_kwargs',{}),'enable_thinking':False}
   client_wants_chunk_usage=bool((body.get('stream_options') or {}).get('continuous_usage_stats'))
   meter_local=stream and model in MODELS
   if stream:
    body['stream_options']={'include_usage':True}
    if meter_local:body['stream_options']['continuous_usage_stats']=True
   else:body.pop('stream_options',None)
   if cloud_key:body=ext.payload(body,cloud_key)
   start=time.monotonic();queue_s=start-queued
   from swarm_pacing import pace
   phase_wait=pace(worker,W/'state',0.35) if model in MODELS else 0
   if reply.is_cancelled():raise CallerDisconnected('Caller disconnected during pacing')
   if (W/'state/PAUSE').exists():raise RuntimeError('Workers paused by operator')
   start=time.monotonic();queue_s=start-queued
   record('request',**fields,queue_s=queue_s,phase_wait_s=phase_wait,routing=decision)
   cmd=station_relay.curl()+['-N','--max-time','600','-H','Content-Type: application/json','-H','x-switchyard-session-id: '+worker,'-H','x-switchyard-origin: station-worker','--data-binary','@-',ext.transport_url() if cloud_key else station_relay.url()]
   if not stream:
    p=subprocess.run(cmd,input=json.dumps(body),text=True,capture_output=True,timeout=610)
    if p.returncode:raise RuntimeError(p.stderr[:300])
    data=json.loads(p.stdout)
    if data.get('error'):raise RuntimeError(str(data['error'])[:400])
    for ci,c in enumerate(data.get('choices',[])):
     msg=c.get('message') or {};reasoning=reasoning or bool(msg.get('reasoning_content') or msg.get('reasoning'))
     for ti,t in enumerate(msg.get('tool_calls') or []):tool_calls[(ci,ti)]=t.get('id') or str(ti)
    if reply.is_cancelled():raise CallerDisconnected('Caller disconnected; generation cancelled')
    usage=data.get('usage') or {};reply.put({'status':200,'body':data});sent=True
   else:
    stream_signal=ReplyStream(fields,record)
    proc=subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,bufsize=1)
    proc.stdin.write(json.dumps(body));proc.stdin.close();error=[]
    for raw in proc.stdout:
     line=raw.rstrip('\r\n')
     if not line.startswith('data:'): 
      if line:error.append(line)
      continue
     payload=line[5:].strip()
     has_output=False;meter_tokens=None
     if payload!='[DONE]':
      chunk=json.loads(payload)
      if chunk.get('error'):raise RuntimeError(str(chunk['error'])[:400])
      has_output=generated(chunk.get('choices',[]))
      if has_output and first is None:first=time.monotonic()-start
      chunk_usage=chunk.get('usage') or {}
      usage=chunk_usage or usage
      if chunk.get('choices') and chunk_usage:
       meter_tokens=chunk_usage.get('completion_tokens')
       if meter_local and not client_wants_chunk_usage:
        # Keep the worker's existing SSE format, including its final usage frame.
        line='data: '+json.dumps({k:v for k,v in chunk.items() if k!='usage'},separators=(',',':'),ensure_ascii=False)
      for ci,c in enumerate(chunk.get('choices',[])):
       delta=c.get('delta') or {};reasoning=reasoning or bool(delta.get('reasoning_content') or delta.get('reasoning'))
       for ti,t in enumerate(delta.get('tool_calls') or []):
        key=(c.get('index',ci),t.get('index',ti));tool_calls[key]=t.get('id') or tool_calls.get(key,str(key))
     if not sent:reply.put({'status':200,'stream':True});sent=True
     reply.put({'sse':line+'\n\n'})
     if has_output or (stream_signal.started and meter_tokens is not None):
      stream_signal.forwarded(time.monotonic(),meter_tokens)
    rc=proc.wait(timeout=10)
    if rc or not sent:raise RuntimeError((proc.stderr.read() or '\n'.join(error) or 'Empty model response')[:400])
    reply.put({'done':True})
   elapsed=time.monotonic()-start
   record('complete',**fields,cached_prompt_tokens=(usage.get('prompt_tokens_details') or {}).get('cached_tokens'),reply_started=bool(stream_signal and stream_signal.started),meter_tokens=stream_signal.tokens if stream_signal else None,tool_call_count=len(tool_calls),reasoning_stream=reasoning,routing=decision,prompt_tokens=usage.get('prompt_tokens',0),completion_tokens=usage.get('completion_tokens',0),duration_s=elapsed,queue_s=queue_s,end_to_end_s=time.monotonic()-queued,time_to_first_token_s=first,status=200)
  except Exception as e:
   if proc and proc.poll() is None:proc.kill();proc.wait()
   if lease and not isinstance(e,CallerDisconnected):ext.report_failure(cloud_key,type(e).__name__)
   record('cancelled' if isinstance(e,CallerDisconnected) else 'end',**fields,meter_tokens=stream_signal.tokens if stream_signal else None,error=str(e))
   if retry_on_local(model,decision,e,sent) and not reply.is_cancelled() and not (W/'state/PAUSE').exists():
    original['_routing_decision']={**decision,'reason':'local-fallback','retry_of':rid,'rejected_model':model}
    jobs[MODELS[0]].put((worker,original,reply,queued))
    continue
   reply.put({'status':502,'body':{'error':{'message':str(e)}}})
  finally:
   if stream_signal:stream_signal.close()
   if lease:lease.close()
   jobs[model].task_done()
class Server(socketserver.ThreadingUnixStreamServer):daemon_threads=True
class Handler(socketserver.StreamRequestHandler):
 def handle(self):
  reply=None;admission_id=None
  try:
   line=self.rfile.readline(1048577)
   if len(line)>1048576:raise ValueError('Request too large')
   body=json.loads(line)
   original_messages=body.get("messages") or []
   original_inbound_kind="result" if original_messages and original_messages[-1].get("role")=="tool" else "request"
   import openclaw_result_bridge
   restored_results=openclaw_result_bridge.repair(self.server.worker,body)
   import worker_feedback
   worker_feedback.apply(self.server.worker,body)
   try:
    import adaptive_policy
    model,decision=adaptive_policy.choose(self.server.worker,body,{m:q.qsize() for m,q in jobs.items()},reserve=True)
    decision['native_tool_results_restored']=restored_results
    admission_id=decision.get('admission_id')
    messages=body.get('messages') or []
    decision['inbound_kind']=original_inbound_kind
    body['_routing_decision']=decision
   except ImportError:model=json.loads((W/'config/worker-models.json').read_text()).get(self.server.worker,MODELS[0])
   if model not in jobs:
    import external_routing as ext
    if model not in [c['id'] for c in ext.model_status(ext.load())]:raise ValueError('Unknown configured model')
    with pool_lock:
     if model not in jobs:
      jobs[model]=queue.Queue()
      for _ in range(2):threading.Thread(target=dispatch,args=(model,),daemon=True).start()
   reply=ReplyQueue(self.connection);reply.admission_id=admission_id;jobs[model].put((self.server.worker,body,reply,time.monotonic()))
   response_deadline=time.monotonic()+1860
   while True:
    try:result=reply.get(timeout=3)
    except queue.Empty:
     if reply.is_cancelled():break
     if time.monotonic()>response_deadline:raise TimeoutError('Broker response deadline exceeded')
     continue
    self.wfile.write(json.dumps(result).encode()+b'\n');self.wfile.flush()
    if result.get('done') or 'body' in result:break
  except (BrokenPipeError,ConnectionResetError):pass
  except Exception as e:
   try:self.wfile.write(json.dumps({'status':502,'body':{'error':{'message':str(e)}}}).encode()+b'\n')
   except OSError:pass
  finally:
   if reply is not None:reply.cancelled.set()
   if admission_id:
    import adaptive_policy
    adaptive_policy.release_admission(admission_id)
if __name__=='__main__':
 prune_stale()
 if os.getenv('TOKENFACTORY_ROLLING_START')!='1':record('server_started')
 threading.Thread(target=queue_reaper,daemon=True).start()
 for model in MODELS:
  for _ in range(32 if model.startswith('glm') else 8):threading.Thread(target=dispatch,args=(model,),daemon=True).start()
 for w in json.loads((R/'roster.json').read_text()):
  path=R/'workers'/w['id']/'state/model.sock'
  staging=path.with_name('.model-'+str(os.getpid())+'.sock')
  staging.unlink(missing_ok=True)
  s=Server(str(staging),Handler);s.worker=w['id']
  os.chmod(staging,0o666);os.replace(staging,path)
  threading.Thread(target=s.serve_forever,daemon=True).start()
 threading.Event().wait()
