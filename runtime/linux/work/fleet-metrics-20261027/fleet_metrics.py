"""Read-only, durable accounting from trusted fleet validation and routing logs."""
import bisect, copy, gzip, os, argparse, collections, datetime, hashlib, http.server, json, pathlib, sqlite3, threading, time
BEAM='reflection/Beam-1.0-501B-A23B-NVFP4'
FLINT='flint-nvfp4'
CLOUD_MODELS=('nvidia/zai-org/glm-5.3','nvidia/zai-org/glm-5.3-flash','nvidia/moonshotai/kimi-k2.6','nvidia/deepseek-ai/deepseek-v4-pro','nvidia/nvidia/nemotron-3-ultra')
ROUTED_MODELS=(FLINT,BEAM,*CLOUD_MODELS)
OVERFLOW_DEFINITION='Successful cloud deliveries caused by local overload or local unavailability divided by all successful completed routed client deliveries. Quality escalations and context-only spillover remain in the denominator, but not the numerator. Failed transport attempts and internal provider retries are excluded.'
DEFINITIONS={
 'task_complete_count':'Distinct host-accepted worker/task pairs. Completion credited to the last successfully delivered model response before validation.',
 'error_count':'Host-rejected submissions plus explicitly rejected model response formats. One failed submission is one error, not one error per failed assertion. Budget-only incomplete checkpoints and infrastructure/transport failures are excluded.',
 'escalation_count':'New quality/difficulty handoffs Flint to Beam, then Beam to external: Switchyard recovery, independent-check failure, or rejected Flint response. Held/latched follow-up requests and capacity/context spillovers are excluded.',
 'output_quality_pct':'100 * validation_pass_count / (validation_pass_count + validation_fail_count). Binary host-acceptance grade averaged across submitted attempts, including repairs. Null without graded attempts; not a subjective review or manufacturing/safety qualification.',
 'model_attribution':'Validation outcomes use the last successful response for that same worker/task before the check (timestamps have one-second precision). This is operational credit, not proof of which model caused a mistake in a mixed-model task. Missing historical model identity is unknown; it is never inferred from the current selection.',
 'escalation_attribution':'Escalation counters belong to the source model (Flint or Beam), with escalation_received_count on the selected destination model.',
 'coverage':'Backfilled from retained host logs, then updated incrementally. Not an all-time total if older logs were removed. Individual shell/tool failures not evaluated by a host validator are not counted as proven mistakes.'}

def stamp(value):
 if isinstance(value,(int,float)):return float(value)
 return datetime.datetime.fromisoformat(value.replace('Z','+00:00')).timestamp()
def model(value):return BEAM if value in ('beam',BEAM) else FLINT if value in ('flint',FLINT) else value or 'unknown'
def empty():return dict(task_complete_count=0,error_count=0,escalation_count=0,escalation_received_count=0,validation_pass_count=0,validation_fail_count=0,malformed_response_count=0,transport_error_count=0,infrastructure_error_count=0,budget_checkpoint_count=0,budget_continuation_count=0,model_request_count=0,output_quality_pct=None)
def finalize(x):
 n=x['validation_pass_count']+x['validation_fail_count'];x['graded_attempt_count']=n;x['output_quality_pct']=round(100*x['validation_pass_count']/n,2) if n else None
 return x
def overflow_view(rows,now):
 # Consume final delivery records, not provider-opening or routing events. A
 # request can try several providers but has only one final client delivery.
 end=now-3;start=end-300;deliveries={};unattributed={}
 for source,ts,worker,task,raw in rows:
  if source!='requests' or ts>end:continue
  x=json.loads(raw)
  if not x.get('ok'):continue
  request_id=x.get('request_id') or x.get('id')
  request_start=x.get('started_at') or x.get('at')
  identity=(worker,'id',str(request_id)) if request_id else (worker,'start',str(request_start),task) if request_start is not None else (worker,'unidentified',raw)
  selected=model(x.get('selected_model') or x.get('model'))
  reason=x.get('route_reason') or x.get('reason') or ''
  if selected not in ROUTED_MODELS:
   unattributed[identity]=ts;deliveries.pop(identity,None);continue
  # Later duplicate/corrected records replace earlier records for the same
  # incoming request. Model identity is exact; legacy Flash is never full GLM.
  unattributed.pop(identity,None);deliveries[identity]=(ts,selected,reason)
 def aggregate(selected):
  by_model={m:{'delivered':0,'overflow':0} for m in ROUTED_MODELS};numerator=0;denominator=0
  for ts,m,reason in selected:
   overflow=m in CLOUD_MODELS and reason.startswith(('private-overflow:local-overload:','private-overflow:beam-unavailable:'))
   denominator+=1;numerator+=int(overflow);by_model[m]['delivered']+=1;by_model[m]['overflow']+=int(overflow)
  return {'numerator':numerator,'denominator':denominator,'percentage':round(100*numerator/denominator,2) if denominator else None,'by_model':by_model}
 window=aggregate(x for x in deliveries.values() if start<=x[0]<=end)
 return {**window,'window_seconds':300,'window_start':datetime.datetime.fromtimestamp(start,datetime.timezone.utc).isoformat(),'window_end':datetime.datetime.fromtimestamp(end,datetime.timezone.utc).isoformat(),'definition':OVERFLOW_DEFINITION,'excluded_unattributed_successes':sum(start<=ts<=end for ts in unattributed.values()),'retained':aggregate(deliveries.values())}

class Ledger:
 def __init__(self,path):
  self.db=sqlite3.connect(path,check_same_thread=False);self.db.execute('pragma journal_mode=WAL')
  self.db.executescript('''CREATE TABLE IF NOT EXISTS observations(id TEXT PRIMARY KEY, source TEXT, ts REAL, worker TEXT, task TEXT, payload TEXT);
CREATE INDEX IF NOT EXISTS obs_source_time ON observations(source,ts);
CREATE INDEX IF NOT EXISTS obs_worker_task ON observations(worker,task,source,ts);
CREATE TABLE IF NOT EXISTS cursors(path TEXT PRIMARY KEY, inode INTEGER, offset INTEGER);
CREATE TABLE IF NOT EXISTS ingest_errors(path TEXT PRIMARY KEY, count INTEGER);''');self.db.commit()
 def ingest(self,path,source):
  path=pathlib.Path(path)
  if not path.exists():return
  st=path.stat();key=str(path);prior=self.db.execute('select inode,offset from cursors where path=?',(key,)).fetchone()
  offset=prior[1] if prior and prior[0]==st.st_ino and prior[1]<=st.st_size else 0
  with self.db, path.open('rb') as f:
   f.seek(offset)
   while True:
    begin=f.tell();line=f.readline()
    if not line or not line.endswith(b'\n'):f.seek(begin);break
    try:
     x=json.loads(line);value=x.get('finished_at') or x.get('at') or x.get('started_at');at=stamp(value) if value is not None else 0
     if not at and source!='requests':raise ValueError('Missing timestamp')
     identity=hashlib.sha256((source+'\n'+json.dumps(x,sort_keys=True,separators=(',',':'))).encode()).hexdigest()
     self.db.execute('insert or ignore into observations values(?,?,?,?,?,?)',(identity,source,at,x.get('worker'),x.get('task'),json.dumps(x)))
    except (ValueError,TypeError,KeyError):self.db.execute('insert into ingest_errors values(?,1) on conflict(path) do update set count=count+1',(key,))
   self.db.execute('insert or replace into cursors values(?,?,?)',(key,st.st_ino,f.tell()))

 def block(self,lo,hi,source=None):
  sources=(source,) if source else ('requests','events','routing')
  # The existing (source,ts) index bounds each read. The stable ID breaks ties.
  sql='select source,ts,worker,task,payload from observations where source in ('+','.join('?'*len(sources))+') and ts>? and ts<=? order by ts,id'
  return self.db.execute(sql,(*sources,lo,hi)).fetchall()

 def fold(self,c,lo,hi,limit):
  rows=self.block(lo,hi)
  parsed=[(source,ts,w,t,json.loads(raw)) for source,ts,w,t,raw in rows]; del rows
  requests=collections.defaultdict(list);checkpoints=collections.defaultdict(list)
  def add_request(ts,w,t,x):
   if ts>0 and x.get('ok'):requests[w,t].append((ts,model(x.get('selected_model') or x.get('model'))))
  for source,ts,w,t,x in parsed:
   if source=='requests':
    if ts==0:c.untimed+=1
    add_request(ts,w,t,x)
   elif source=='events' and x.get('kind') in ('turn-budget-checkpoint','native-budget-checkpoint','native-budget-finished'):
    checkpoints[w,t].append(ts)
   if ts>0 and (c.first is None or ts<c.first):c.first=ts
  last={k:v[-1] for k,v in requests.items()}
  for _,ts,w,t,raw in self.block(hi,min(hi+1,limit),'requests'):add_request(ts,w,t,json.loads(raw))
  def owner(w,t,ts):
   r=requests.get((w,t),())
   i=bisect.bisect_left(r,ts+1,key=lambda item:item[0])-1
   return r[i][1] if i>=0 else c.last.get((w,t),'unknown')
  agents,models,total=c.agents,c.models,c.total
  def bump(w,m,key):
   a=agents.setdefault(w,{'id':w,'counters':empty(),'by_model':{}});b=a['by_model'].setdefault(m,empty());g=models.setdefault(m,empty())
   for target in (a['counters'],b,g,total):target[key]+=1
  accepted,hard_escalated,beam_escalated=c.accepted,c.hard,c.beam
  event_counts=c.events;missing_model=c.missing
  for source,ts,w,t,x in parsed:
   m=model(x.get('selected_model') or x.get('model'));reason=x.get('reason','').removeprefix('private-escalation:')
   if source=='requests':
    bump(w,m,'model_request_count')
    if not x.get('ok'):bump(w,m,'transport_error_count')
   elif source=='events':
    kind=x.get('kind');event_counts[kind]+=1;m=owner(w,t,ts)
    if kind=='case-accepted' and (w,t) not in accepted:
     accepted.add((w,t));bump(w,m,'task_complete_count');bump(w,m,'validation_pass_count');missing_model+=m=='unknown'
    elif kind=='private-user-repair-request':
     # Older controllers sometimes mislabeled budget-only incomplete files.
     incomplete=any(s in x.get('error','') for s in ('No such file or directory','Missing structured','Missing substantive','Missing workflow','Expecting value','Unterminated string'))
     times=checkpoints.get((w,t),[])
     i=bisect.bisect_right(times,ts)-1
     prior=times[i] if i>=0 else c.checkpoints.get((w,t),-1e30)
     checkpoint=0<=ts-prior<=90
     if not (incomplete and checkpoint):
      bump(w,m,'error_count');bump(w,m,'validation_fail_count');missing_model+=m=='unknown'
    elif kind=='worker-failure':bump(w,'unknown','infrastructure_error_count')
    elif kind=='turn-budget-checkpoint':bump(w,m,'budget_checkpoint_count')
    elif kind=='private-user-budget-continuation':bump(w,m,'budget_continuation_count')
   elif source=='routing':
    if reason.startswith('beam-response-escalation:'):bump(w,BEAM,'error_count');bump(w,BEAM,'malformed_response_count')
    if reason.startswith('beam-quality-escalation:') and m not in (BEAM,FLINT,'unknown') and (w,t) not in beam_escalated:
     bump(w,BEAM,'escalation_count');bump(w,m,'escalation_received_count');beam_escalated.add((w,t))
    malformed=reason.startswith('flint-response-escalation:') or reason=='stream-failure:ValueError'
    if malformed:bump(w,FLINT,'error_count');bump(w,FLINT,'malformed_response_count')
    escalate=reason=='switchyard-recovery' or reason=='independent-check-failures' or reason.startswith('flint-response-escalation:')
    # A latched response validation failure opens one recovery episode.
    if reason.startswith('latched:stream-failure:') and (w,t) not in hard_escalated:escalate=True
    if escalate:
     bump(w,FLINT,'escalation_count');bump(w,m,'escalation_received_count')
     if reason!='switchyard-recovery':hard_escalated.add((w,t))
  c.missing=missing_model;c.count+=len(parsed)
  c.last.update({k:v[1] for k,v in last.items()})
  c.checkpoints.update({k:v[-1] for k,v in checkpoints.items()})
  c.until=hi

 def snapshot(self,roster,now=None):
  now=time.time() if now is None else now; limit=now-3
  c=getattr(self,'checkpoint',None)
  if c is None:
   c=self.checkpoint=QualityCheckpoint()
   path=getattr(self,'checkpoint_file',None)
   if path and path.exists():c=self.checkpoint=QualityCheckpoint.load(path)
  # If a source imports an observation older than our finalized boundary, rebuild
  # from the authoritative ledger. Normal late arrivals stay inside the live hour.
  highest=self.db.execute('select coalesce(max(rowid),0) from observations').fetchone()[0]
  if highest<c.highwater or (c.highwater and highest>c.highwater and self.db.execute('select 1 from observations where rowid>? and ts<=? limit 1',(c.highwater,c.until+1)).fetchone()):
   c=self.checkpoint=QualityCheckpoint()
  c.highwater=highest
  archive_until=(int((limit-3600)//300))*300
  if c.until<archive_until:
   if c.until<0:
    lows=[v for (v,) in (self.db.execute('select min(ts) from observations where source=?',(k,)).fetchone() for k in ('requests','events','routing')) if v is not None]
    if lows:self.fold(c,-1,min(archive_until,max(0,min(lows))),limit)
    else:c.until=archive_until
   # Legacy zero timestamps are counted once. Skip empty years before the first dated event.
   if c.until==0:
    lows=[v for (v,) in (self.db.execute('select min(ts) from observations where source=? and ts>0',(k,)).fetchone() for k in ('requests','events','routing')) if v is not None]
    if lows:c.until=min(archive_until,min(lows)-.001)
   while c.until<archive_until:self.fold(c,c.until,min(archive_until,c.until+3600),limit)
   if getattr(self,'checkpoint_file',None):c.save(self.checkpoint_file)
  current=c.overlay();self.fold(current,c.until,limit,limit)
  agents,models,total=current.agents,current.models,current.total
  for w in roster:
   agent=agents.setdefault(w['id'],{'id':w['id'],'counters':empty(),'by_model':{}})
   for k in ('runtime','title','project'):agent[k]=w.get(k)
  for a in agents.values():
   finalize(a['counters'])
   for counts in a['by_model'].values():finalize(counts)
  for counts in models.values():finalize(counts)
  recent=self.block(limit-3600,limit,'requests')
  overflow=overflow_view(recent,now);overflow['retained_seconds']=3600
  iso=lambda ts:datetime.datetime.fromtimestamp(ts,datetime.timezone.utc).isoformat()
  return {'schema_version':1,'updated_at':iso(now),'observation_start':iso(current.first if current.first is not None else now) if current.count else None,'definitions':DEFINITIONS,'switchyard_overflow':overflow,'totals':finalize(total),'by_model':models,'by_agent':agents,'coverage':{'retained_observations':current.count,'requests_without_timestamp':current.untimed,'outcomes_without_model_identity':current.missing,'unparseable_log_lines':sum(x[0] for x in self.db.execute('select count from ingest_errors')),'settlement_delay_seconds':3,'event_counts':dict(current.events),'live_detail_seconds':3600}}

class QualityCheckpoint:
 def __init__(self):
  self.until=-1;self.highwater=0;self.count=0;self.first=None;self.untimed=0;self.missing=0
  self.agents={};self.models={m:empty() for m in (*ROUTED_MODELS,'unknown')};self.total=empty()
  self.events=collections.Counter();self.last={};self.checkpoints={};self.accepted=set();self.hard=set();self.beam=set()
 def overlay(self):
  value=copy.copy(self)
  for k in ('agents','models','total'):setattr(value,k,copy.deepcopy(getattr(self,k)))
  for k in ('events','last','checkpoints','accepted','hard','beam'):setattr(value,k,getattr(self,k).copy())
  return value
 def save(self,path):
  data=vars(self).copy()
  for k in ('last','checkpoints'):data[k]=[[w,t,v] for (w,t),v in data[k].items()]
  for k in ('accepted','hard','beam'):data[k]=list(data[k])
  tmp=path.with_suffix('.tmp');tmp.write_bytes(gzip.compress(json.dumps(data,separators=(',',':')).encode(),compresslevel=1));os.replace(tmp,path)
 @classmethod
 def load(cls,path):
  data=json.loads(gzip.decompress(path.read_bytes()));v=cls()
  for k in ('last','checkpoints'):data[k]={(w,t):x for w,t,x in data[k]}
  for k in ('accepted','hard','beam'):data[k]=set(map(tuple,data[k]))
  data['events']=collections.Counter(data['events']);v.__dict__.update(data);return v

def main():
 p=argparse.ArgumentParser();p.add_argument('--fleet-root',type=pathlib.Path,required=True);p.add_argument('--routing-root',type=pathlib.Path,required=True);p.add_argument('--state-dir',type=pathlib.Path,required=True);p.add_argument('--host',default='__DGX_ANY_ADDRESS__');p.add_argument('--port',type=int,default=3106);args=p.parse_args()
 args.state_dir.mkdir(parents=True,exist_ok=True);ledger=Ledger(args.state_dir/'metrics.sqlite');ledger.checkpoint_file=args.state_dir/'quality-checkpoint-v1.json.gz';lock=threading.Lock();current={};health={'ok':False};stop=threading.Event()
 def refresh():
  while not stop.is_set():
   try:
    for path,source in [(args.fleet_root/'model-requests.jsonl','requests'),(args.fleet_root/'events.jsonl','events'),(args.routing_root/'routing-events.jsonl','routing'),(pathlib.Path('__DGX_LINUX_HOME__/work/vm-workloads-20261028/model-requests.jsonl'),'requests')]:ledger.ingest(path,source)
    roster=json.loads((args.fleet_root/'roster.json').read_text());roster=roster if isinstance(roster,list) else roster['workers']
    value=ledger.snapshot(roster);tmp=args.state_dir/'metrics.tmp';tmp.write_text(json.dumps(value,indent=2)+'\n');tmp.replace(args.state_dir/'metrics.json')
    with lock:current.clear();current.update(value);health.update(ok=True,last_success=time.time(),error=None)
   except Exception as e:
    with lock:health.update(ok=False,error=type(e).__name__+': '+str(e))
   stop.wait(5)
 class View(http.server.BaseHTTPRequestHandler):
  def log_message(self,*args):pass
  def do_GET(self):
   with lock:
    if self.path=='/api/metrics':value=current if current else {'error':'Metrics initializing'};code=200 if current and health['ok'] else 503
    elif self.path=='/health':value=dict(health);code=200 if health['ok'] else 503
    else:self.send_error(404);return
    raw=json.dumps(value).encode()
   self.send_response(code);self.send_header('Content-Type','application/json');self.send_header('Cache-Control','no-store');self.send_header('Content-Length',str(len(raw)))
   origin=self.headers.get('Origin','')
   if origin in ('http://__DGX_CORE_HOST__:3105','http://localhost:3105','http://__DGX_LOOPBACK__:3105'):self.send_header('Access-Control-Allow-Origin',origin);self.send_header('Vary','Origin')
   self.end_headers();self.wfile.write(raw)
 thread=threading.Thread(target=refresh,daemon=True);thread.start();server=http.server.ThreadingHTTPServer((args.host,args.port),View)
 try:server.serve_forever()
 finally:stop.set();thread.join(15);server.server_close()
if __name__=='__main__':main()
