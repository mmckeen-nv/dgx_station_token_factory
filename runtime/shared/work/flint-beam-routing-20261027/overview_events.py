"""Content-free events from actual admission, routing and escalation paths."""
import fcntl,json,re,threading,time,uuid
from pathlib import Path
ROOT=Path('__DGX_LINUX_HOME__/work/flint-beam-routing-20261027')
local=threading.local()
MODELS={'flint','beam','glm','glm_flash','kimi','deepseek','nemotron'}
def begin(w):
 local.request_id=uuid.uuid4().hex
 emit(w,'incoming',reason='admitted-request',source='transport')
def emit(w,phase,model=None,source_model=None,reason='',source='transport'):
 worker=str(w.get('id',''))
 if not re.fullmatch(r'(?:hermes|opencode|openclaw|ubuntu|windows)-\d{2}',worker):return
 if phase not in ('incoming','route','escalation','decision'):return
 row={'id':uuid.uuid4().hex,'request_id':getattr(local,'request_id',None),'at':time.time(),'worker':worker,'phase':phase,'reason':re.sub(r'[^a-zA-Z0-9_.:-]','-',str(reason))[:180],'source':str(source)[:80]}
 if model in MODELS:row['model']=model
 if source_model in MODELS:row['source_model']=source_model
 try:
  with (ROOT/'overview-events.jsonl').open('a') as f:
   fcntl.flock(f,fcntl.LOCK_EX);f.write(json.dumps(row)+'\n')
 except OSError:pass # Observation must never prevent a model request.
