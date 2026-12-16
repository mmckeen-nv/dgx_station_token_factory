"""Thirty continuously supervised private agent sessions; no inter-agent chat."""
import base64,concurrent.futures,fcntl,hashlib,http.server,json,os,random,re,secrets,signal,sqlite3,subprocess,threading,time,urllib.error,urllib.request,uuid
from pathlib import Path
from cases import make,verify_case
from stream_events import StreamEvents
from continuation_control import capture_session, fingerprint, incomplete, checkpoint_feedback, stop_budget_turn, recover_context_rejection
from flint_router import open_request as routed_open, routing_status
from context_budget import admit, effective_context, model_metadata, ContextBudgetError

ROOT=Path(__file__).resolve().parent
OLD=Path('__DGX_LINUX_HOME__/work/portfolio-load-20261027')
IMAGE='sha256:27248893b6e2802a5df413c58ff64fb20fe0e76a52551908b9a784e04cd473c7'
MODEL='reflection/Beam-1.0-501B-A23B-NVFP4'
UPSTREAM='http://__DGX_LOOPBACK__:8005';PORT=41871;NODE='/tools/node-v24.22.1-linux-arm64/bin'
OC='/opencode/node_modules/.bin/opencode';CLAW='/tools/openclaw/node_modules/.bin/openclaw'
OWNER='autonomous-fleet-20261027'
CONTEXT_WINDOW=524288
MAX_OUTPUT_TOKENS=32768
MAX_INPUT_TOKENS=CONTEXT_WINDOW-MAX_OUTPUT_TOKENS
# Fleet-wide request budget; backend cache and slot limits apply separately.
ACTIVE_TOKEN_BUDGET=30*CONTEXT_WINDOW

def request_fits(input_tokens,output_tokens):
    return input_tokens>=0 and 0<output_tokens<=MAX_OUTPUT_TOKENS and input_tokens+output_tokens<=CONTEXT_WINDOW
TURN_CALL_BUDGET=24
# Legacy Hermes requires a positive integer. Only its turns skip the proxy budget.
HERMES_TURNS=2**63-1
BUDGET_CHECKPOINT_GRACE=10

def human_delay(kind):
    # Independent draws on every cycle; no common cadence or global broadcast.
    return random.SystemRandom().uniform(*{'startup':(0,60),'think':(8,40),'heartbeat':(35,80)}[kind])

def next_heartbeat(w):w['next_ping']=time.time()+human_delay('heartbeat')

def reset_session(w):w['session']=str(uuid.uuid4()) if w['runtime']=='openclaw' else None
stop=threading.Event();guard=threading.RLock();condition=threading.Condition(guard);tokenizers=threading.Semaphore(4)
workers={};active=0;active_tokens=0;admission=8;health={'model':True,'disk':True};db=None;boot=time.monotonic()

def atomic(path,value):
    path.parent.mkdir(parents=True,exist_ok=True);tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(value,indent=2)+'\n');tmp.chmod(0o600);tmp.replace(path)

def request_json(url,data=None,timeout=20,headers=None):
    r=urllib.request.Request(url,None if data is None else json.dumps(data).encode(),headers={'Content-Type':'application/json',**(headers or {})})
    with urllib.request.urlopen(r,timeout=timeout) as h:return json.load(h)

def event(worker,kind,**kw):
    row={'at':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),'worker':worker,'kind':kind,**kw}
    with guard:
        with (ROOT/'events.jsonl').open('a') as f:f.write(json.dumps(row)+'\n')

def env(w):return ['PATH='+NODE+':/usr/local/bin:/usr/bin:/bin','HOME=/state/home','NODE_EXTRA_CA_CERTS=','OMP_NUM_THREADS=1','OPENBLAS_NUM_THREADS=1','MKL_NUM_THREADS=1','QT_QPA_PLATFORM=offscreen']

def docker(w,args,**kw):return subprocess.run(['docker','exec',w['container'],*args],capture_output=True,text=True,**kw)

def inspect(w):
    r=subprocess.run(['docker','inspect',w['container']],capture_output=True,text=True)
    if r.returncode:return None
    x=json.loads(r.stdout)[0]
    if x['Config'].get('Labels',{}).get('swarm.autonomous.owner')!=OWNER:raise RuntimeError('Container ownership mismatch')
    return x

def halt(w):
    if inspect(w):subprocess.run(['docker','stop','--timeout','5',w['container']],capture_output=True,timeout=20)
    if w.get('server'):
        try:w['server'].wait(timeout=10)
        except subprocess.TimeoutExpired:w['server'].terminate()

import field_assignment as field

def setup(w):
    if w['id'] in field.TITLES:
        w['title']=field.TITLES[w['id']]
        w['brief']=w['title']+' • use the current field experiment only'
        if not (w['root']/'state/field-v1').exists():
            w['sequence']+=1
            reset_session(w)
            remember(w)
            (w['root']/'state/field-v1').write_text(str(w['sequence']))
    r=w['root'];state=r/'state'
    for d in ('workspace','inputs','reference','state','logs'):(r/d).mkdir(exist_ok=True)
    for d in ('inputs','reference'):(r/'workspace'/d).mkdir(exist_ok=True)
    (state/'home').mkdir(exist_ok=True)
    prior=inspect(w)
    if prior:
        halt(w) # Fence a surviving attempt before controller recovery.
        if w['runtime']=='openclaw':
            # Native state ownership rejects fresh heartbeats from an old PID
            # namespace for up to 90s. Honor its lease instead of bypassing it.
            w['status']='lease-wait';w['next_action_at']=time.time()+95
            event(w['id'],'native-lease-wait',seconds=95)
            if stop.wait(95):return
        subprocess.run(['docker','start',w['container']],check=True,capture_output=True)
    else:
        args=['docker','run','-d','--name',w['container'],'--label','swarm.autonomous.owner='+OWNER,'--runtime=runc','--network=host','--cgroup-parent=swarmworkers.slice','--cpus=1.5','--memory=4g','--pids-limit=768','--ulimit','nproc=65536:65536','--user=1000:1000','--env','NVIDIA_VISIBLE_DEVICES=void','--env','QT_QPA_PLATFORM=offscreen','--env','OMP_NUM_THREADS=1','--env','OPENBLAS_NUM_THREADS=1',
              '--mount',f'type=bind,src={r/"workspace"},dst=/workspace','--mount',f'type=bind,src={r/"inputs"},dst=/inputs,readonly','--mount',f'type=bind,src={r/"reference"},dst=/reference,readonly',
              '--mount',f'type=bind,src={r/"inputs"},dst=/workspace/inputs,readonly','--mount',f'type=bind,src={r/"reference"},dst=/workspace/reference,readonly','--mount',f'type=bind,src={state},dst=/state',
              '--mount',f'type=bind,src={OLD/"tools"},dst=/tools,readonly','--mount','type=bind,src=__DGX_LINUX_HOME__/work/harness-benchmark-20261027/sandbox/tools,dst=/opencode,readonly','--workdir=/workspace','--entrypoint=/bin/sleep','station-warehouse:cpp' if w['id']=='opencode-02' else IMAGE,'infinity']
        subprocess.run(args,check=True,capture_output=True)
    if w['runtime']=='hermes':
        home=state/'hermes';home.mkdir(exist_ok=True)
        atomic(home/'config.yaml',{'model':{'default':MODEL,'provider':'custom','base_url':f'http://__DGX_LOOPBACK__:{PORT}/v1','api_key':w['key'],'context_length':effective_context(),'max_tokens':MAX_OUTPUT_TOKENS},'terminal':{'backend':'local','cwd':'/workspace'},'agent':{'max_turns':HERMES_TURNS,'reasoning_effort':'low','api_max_retries':1,'verify_on_stop':False,'coding_instructions':'Follow the private current research task. You may implement and run bounded experiments, tests and interactive evidence in your own workspace. Preserve source and checkpoints.'},'compression':{'enabled':True}})
    elif w['runtime']=='opencode':
        atomic(state/'opencode.json',{'model':'fleet/'+MODEL,'small_model':'fleet/'+MODEL,'enabled_providers':['fleet'],'autoupdate':False,'share':'disabled','permission':'allow','lsp':False,'formatter':False,'compaction':{'auto':True},'agent':{'build':{'steps':TURN_CALL_BUDGET}},'provider':{'fleet':{'npm':'@ai-sdk/openai-compatible','options':{'baseURL':f'http://__DGX_LOOPBACK__:{PORT}/v1','apiKey':w['key']},'models':{MODEL:{'name':'Fleet Beam','limit':{'context':effective_context(),'output':MAX_OUTPUT_TOKENS}}}}},'tools':{'task':False,'question':False,'webfetch':False,'websearch':False}})
        w['oc_env']=env(w)+['OPENCODE_CONFIG=/state/opencode.json','OPENCODE_DISABLE_PROJECT_CONFIG=1','XDG_CONFIG_HOME=/state/oc-config','XDG_DATA_HOME=/state/oc-data','XDG_CACHE_HOME=/state/oc-cache','OPENCODE_SERVER_PASSWORD='+w['key']]
        log=(r/'logs/opencode-server.log').open('a')
        w['server']=subprocess.Popen(['docker','exec',w['container'],'env',*w['oc_env'],OC,'serve','--hostname','__DGX_LOOPBACK__','--port',str(w['port'])],stdout=log,stderr=subprocess.STDOUT)
        deadline=time.monotonic()+60
        while time.monotonic()<deadline:
            try:
                if request_json(f'http://__DGX_LOOPBACK__:{w["port"]}/global/health',headers={'Authorization':'Basic '+base64.b64encode(('opencode:'+w['key']).encode()).decode()}).get('healthy'):break
            except Exception:pass
            if stop.wait(.5):return
        else:raise RuntimeError('OpenCode service did not become healthy')
    else:
        (state/'claw').mkdir(exist_ok=True)
        atomic(state/'openclaw.json',{'models':{'providers':{'fleet':{'baseUrl':f'http://__DGX_LOOPBACK__:{PORT}/v1','apiKey':w['key'],'api':'openai-completions','models':[{'id':MODEL,'name':'Fleet Beam','reasoning':True,'input':['text'],'contextWindow':effective_context(),'maxTokens':MAX_OUTPUT_TOKENS}]}}},'agents':{'defaults':{'workspace':'/workspace','skipBootstrap':True,'model':{'primary':'fleet/'+MODEL}}},'tools':{'profile':'coding','deny':['sessions_spawn','sessions_send','sessions_list','sessions_history','agents_list','subagents','message','cron','gateway','web_search','web_fetch'],'exec':{'security':'full','ask':'off'}},'plugins':{'enabled':False}})
    if w['runtime']=='openclaw':
        ui_root=Path('__DGX_LINUX_HOME__/work/sphere-dashboard/native-ui-state');ui_root.mkdir(mode=0o700,exist_ok=True)
        tokenfile=ui_root/(w['id']+'.token')
        if not tokenfile.exists():tokenfile.write_text(secrets.token_urlsafe(32));tokenfile.chmod(0o600)
        ui_token=tokenfile.read_text().strip();ui_port=43220+int(w['id'].split('-')[-1]);public_port=43120+int(w['id'].split('-')[-1])
        config=json.loads((state/'openclaw.json').read_text())
        config['gateway']={'mode':'local','bind':'loopback','port':ui_port,'auth':{'mode':'token','token':ui_token},'controlUi':{'allowedOrigins':[f'http://__DGX_LOOPBACK__:{public_port}',f'http://localhost:{public_port}',f'http://__DGX_LOOPBACK__:{ui_port}']}}
        atomic(state/'openclaw.json',config)
        log=(r/'logs/openclaw-gateway.log').open('a')
        w['server']=subprocess.Popen(['docker','exec','--workdir','/workspace',w['container'],'env',*env(w),'OPENCLAW_STATE_DIR=/state/claw','OPENCLAW_CONFIG_PATH=/state/openclaw.json',CLAW,'gateway','run','--bind','loopback','--port',str(ui_port)],stdout=log,stderr=subprocess.STDOUT)
        deadline=time.monotonic()+120
        while time.monotonic()<deadline:
            try:
                with urllib.request.urlopen(f'http://__DGX_LOOPBACK__:{ui_port}/healthz',timeout=2) as response:
                    if response.status==200:break
            except Exception:pass
            if w['server'].poll() is not None:raise RuntimeError('Native OpenClaw gateway exited; see worker gateway log')
            if stop.wait(1):return
        else:raise RuntimeError('Native OpenClaw gateway did not become ready')
    w['status']='ready';w['error']=None;event(w['id'],'worker-ready',runtime=w['runtime'])

class Proxy(http.server.BaseHTTPRequestHandler):
    protocol_version='HTTP/1.0'
    def log_message(self,*args):pass
    def do_GET(self):
        if self.path!='/v1/models':self.send_error(404);return
        body=json.dumps({'object':'list','data':[model_metadata(MODEL)]}).encode();self.send_response(200);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
    def error(self,code,message,error_code=None):
        body=json.dumps({'error':{'message':message,'type':'invalid_request_error','code':error_code or ('context_length_exceeded' if code==400 else 'worker_admission')}}).encode()
        self.send_response(code);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
    def do_POST(self):
        global active,active_tokens
        if self.path!='/v1/chat/completions':self.send_error(404);return
        key=self.headers.get('Authorization','').removeprefix('Bearer ')
        with guard:
            w=next((w for w in workers.values() if secrets.compare_digest(key,w['key'])),None)
            if stop.is_set() or (ROOT/'DRAIN').exists():self.error(503,'Agent reset or maintenance in progress; retry after resume');return
            if not w or not w.get('task'):self.error(403,'No admitted private worker turn');return
            if (w['runtime']!='hermes' and w['turn_calls']>=TURN_CALL_BUDGET):
                if not w.get('budget_exhausted_at'):
                    w['budget_exhausted_at']=time.time();w['budget_checkpoints']=w.get('budget_checkpoints',0)+1
                    event(w['id'],'turn-budget-checkpoint',task=w['task'],turn=w['turns'],calls=w['turn_calls'],budget=TURN_CALL_BUDGET)
                w['last_budget_rejection_at']=time.time();w['latest_check']='turn-budget-checkpoint'
                self.error(409,'Private turn budget reached. End this turn; saved work will receive a continuation.',error_code='worker_turn_complete');return
            w['turn_calls']+=1;w['model_calls']+=1;task=w['task'];w['requests']+=1
        data=json.loads(self.rfile.read(int(self.headers['Content-Length'])));stream_events=StreamEvents(w['id']);stream_events.received(data);requested_output=data.pop('max_completion_tokens',None) or data.get('max_tokens') or MAX_OUTPUT_TOKENS
        data.update(model=MODEL,max_tokens=max(1,min(int(requested_output),MAX_OUTPUT_TOKENS)),temperature=.2,top_p=.95,reasoning_effort='low')
        if data.get('stream'):data['stream_options']={'include_usage':True}
        begin=time.monotonic();row={'started_at':time.time(),'worker':w['id'],'task':task,'call':w['model_calls'],'usage':None};admitted=False;headers_sent=False;reservation=0
        try:
            with tokenizers:count=admit(data)
            row['input_tokens']=count;w['context_tokens']=count;row['output_allowance']=data['max_tokens']
            reservation=count+data['max_tokens']
            row['reserved_tokens']=reservation
            with condition:
                while not stop.is_set() and not (ROOT/'DRAIN').exists() and (active>=admission or active_tokens+reservation>ACTIVE_TOKEN_BUDGET or not health['model'] or not health['disk']):condition.wait(2)
                if stop.is_set() or (ROOT/'DRAIN').exists():raise RuntimeError('Fleet stopping or draining')
                active+=1;active_tokens+=reservation;admitted=True;w['active_requests']+=1
            row['queue_seconds']=time.monotonic()-begin
            with routed_open(w,data,row['input_tokens'],telemetry=stream_events) as h:
                row['selected_model']=getattr(h,'selected_model',MODEL);w['selected_model']=row['selected_model'];row['route_reason']=getattr(h,'route_reason',None)
                self.send_response(h.status);self.send_header('Content-Type',h.headers.get('Content-Type','application/json'));self.send_header('X-Model-Router-Selected-Model',row['selected_model']);self.end_headers();headers_sent=True
                if data.get('stream'):
                    for line in h:
                        self.wfile.write(line);self.wfile.flush();w['progress']=time.time()
                        if line.startswith(b'data: ') and line.strip()!=b'data: [DONE]':
                            obj=json.loads(line[6:]);stream_events.delivered(obj)
                            if obj.get('usage'):row['usage']=obj['usage']
                else:
                    raw=h.read();obj=json.loads(raw);row['usage']=obj.get('usage');self.wfile.write(raw);self.wfile.flush();stream_events.delivered(obj);w['progress']=time.time()
            row['ok']=True
        except Exception as e:
            row.update(ok=False,error=type(e).__name__)
            if isinstance(e,urllib.error.HTTPError):row['detail']=e.read(1000).decode(errors='replace')
            if isinstance(e,ContextBudgetError):
                row.update(error='context-budget',detail=str(e))
                if 'Input plus reserved output exceeds enabled target context' in str(e):w['context_rejected']=True
            if not headers_sent:
                try:self.error(400 if isinstance(e,ContextBudgetError) else 503,row.get('detail','Model transport unavailable; preserve files and retry after a short backoff.'))
                except OSError:pass
        finally:
            stream_events.close()
            row['seconds']=time.monotonic()-begin;row['finished_at']=time.time()
            with condition:
                w['requests']-=1
                if admitted:active-=1;active_tokens-=reservation;w['active_requests']-=1
                with (ROOT/'model-requests.jsonl').open('a') as f:f.write(json.dumps(row)+'\n')
                condition.notify_all()

def invocation(w,prompt,task):
    state=w['root']/'state';(state/'prompts').mkdir(exist_ok=True);(state/'prompts'/f'{task}.txt').write_text(prompt)
    if w['runtime']=='hermes':
        args=['env',*env(w),'HERMES_HOME=/state/hermes','HERMES_ENVIRONMENT_HINT='+w['brief'],'hermes','chat','--provider','custom','--model',MODEL,'--ignore-rules','--yolo','--toolsets','terminal,file','--max-turns',str(HERMES_TURNS),'--source','tool','-Q']
        if w.get('session'):args+=['--resume',w['session'],'--no-restore-cwd']
        return args+['-q',prompt]
    if w['runtime']=='opencode':
        args=['env',*w['oc_env'],OC,'run','--attach',f'http://__DGX_LOOPBACK__:{w["port"]}','--dir','/workspace','--format','json','--model','fleet/'+MODEL]
        if w.get('session'):args+=['--session',w['session']]
        return args+[prompt]
    return ['env',*env(w),'OPENCLAW_STATE_DIR=/state/claw','OPENCLAW_CONFIG_PATH=/state/openclaw.json',CLAW,'agent','--agent','main','--model','fleet/'+MODEL,'--session-id',w['session'],'--thinking','low','--timeout','1500','--json','--message-file','/state/prompts/'+task+'.txt']

def validate(w,task,case):
    if w["id"] in field.TITLES:return field.verify(w,task,case)
    if case.get('kind')=='project-release':
        from project_work import validate as validate_project
        from cases import make_basic
        return validate_project(w,task,case,verify_case,make_basic)
    folder=w['root']/'workspace/deliverables'/task
    result=json.loads((folder/'result.json').read_text());evidence=json.loads((folder/'evidence.json').read_text())
    if not isinstance(result,dict) or not result:raise ValueError('Missing structured result receipt')
    if w['runtime']=='hermes' and len((folder/'findings.md').read_text())<100:raise ValueError('Missing substantive analyst findings')
    if w['runtime']=='openclaw':
        workflow=json.loads((folder/'workflow.json').read_text())
        if not isinstance(workflow,dict) or not workflow:raise ValueError('Missing workflow evidence')
    corpus=[json.loads(l) for l in (w['root']/'inputs/corpus.jsonl').read_text().splitlines()] if w['project']=='atlas' else []
    verify_case(case,evidence,corpus)
    extra=''
    if w['runtime']=='opencode':extra=f"\ntry:globals()[{w['project']!r}]('all')\nexcept Exception as e:checks.append({{'name':'implementation','passed':False,'error':str(e)}})\n"
    if w['project']=='fieldbox':extra+=f"\ntry:\n m=mesh('/workspace/deliverables/{task}/model.stl');eq(m['min'],[0,0,0]);eq(m['max'],[{case['pcb_w']+24},{case['pcb_d']+24},35])\n checks.append({{'name':'actual-case-mesh','passed':True}})\nexcept Exception as e:checks.append({{'name':'actual-case-mesh','passed':False,'error':str(e)}})\n"
    if extra:
        source=(OLD/'grade.py').read_text().split("if __name__=='__main__':")[0]+extra+"\nprint('FLEET_CHECK:'+json.dumps(checks))\n"
        r=subprocess.run(['docker','exec','-i',w['container'],'/opt/hermes/.venv/bin/python','-'],input=source,capture_output=True,text=True,timeout=480)
        (w['root']/'logs'/(task+'.checks.log')).write_text(r.stdout+r.stderr)
        line=next((l for l in reversed(r.stdout.splitlines()) if l.startswith('FLEET_CHECK:')),None)
        if not line:raise ValueError('Implementation checker did not return evidence')
        checks=json.loads(line.split(':',1)[1]);failed=[c for c in checks if not c['passed']]
        if failed:raise ValueError(json.dumps(failed)[:2400])
    return {'case_verified':True,'implementation_checked':w['runtime']=='opencode','human_domain_release':'not implied'}

def remember(w):
    with guard:
        db.execute('insert or replace into workers values(?,?,?,?,?)',(w['id'],w['sequence'],w.get('session'),w['accepted'],w['turns']));db.commit()
        atomic(ROOT/'beam-validation-state'/(w['id']+'.json'),{'beam_validation_task':w.get('beam_validation_task'),'beam_validation_failures':w.get('beam_validation_failures',0)})

def one_turn(w,task,prompt):
    w['context_rejected']=False
    w['turn_calls']=0;w['budget_exhausted_at']=0;w['turn_checkpointed']=False;w['turn_token']=uuid.uuid4().hex
    if w.get('latest_check') in ('turn-budget-checkpoint','budget-continuation'):w['latest_check']='continuing-after-budget'
    w['status']='working';w['progress']=time.time();w['turns']+=1
    if db is not None:remember(w) # Reserve the turn before launching its process.
    args=invocation(w,prompt,task);logpath=w['root']/'logs'/f'{task}-turn-{w["turns"]:06d}.log';begin=time.monotonic();w['last_ping']=time.time();next_heartbeat(w)
    event(w['id'],'private-user-prompt',task=task,turn=w['turns'],prompt_sha256=hashlib.sha256(prompt.encode()).hexdigest())
    with logpath.open('a') as log:
        p=subprocess.Popen(['docker','exec','--env','SWARM_TURN_ID='+w['turn_token'],'--workdir','/workspace',w['container'],*args],stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
        last_size=logpath.stat().st_size;last_activity=time.time()
        while p.poll() is None:
            size=logpath.stat().st_size
            if size!=last_size or w['requests']:last_activity=time.time();last_size=size
            if not stop.is_set() and w.get('budget_exhausted_at') and not w['requests'] and time.time()-w['budget_exhausted_at']>=BUDGET_CHECKPOINT_GRACE:
                w['status']='checkpointing';stop_budget_turn(w,p,logpath,env(w),CLAW);w['turn_checkpointed']=True
                event(w['id'],'native-budget-checkpoint',task=task,turn=w['turns'],files_preserved=True,container_restarted=False)
                break
            if stop.wait(1) or (w['runtime']!='hermes' and time.monotonic()-begin>1800) or time.time()-last_activity>300:
                halt(w);p.wait(timeout=20)
                if not stop.is_set():setup(w);w['session']=str(uuid.uuid4()) if w['runtime']=='openclaw' else None
                event(w['id'],'turn-watchdog',idle_seconds=round(time.time()-last_activity),task=task)
                return False,'Turn stopped or exceeded wall/idle deadline; files preserved and old process fenced. Continue from saved artifacts.'
            if time.time()>=w.get('next_ping',0):
                w['last_ping']=time.time();next_heartbeat(w);w['heartbeats']+=1
                event(w['id'],'progress-check',task=task,active_model_requests=w['active_requests'],model_requests_in_flight=w['requests'],seconds_since_model_progress=round(time.time()-w['progress']))
    deadline=time.monotonic()+180
    while w['requests'] and time.monotonic()<deadline and not stop.is_set():time.sleep(.2)
    if w['requests']:raise RuntimeError('Prior requests did not drain; refusing overlapping continuation')
    text=logpath.read_text(errors='replace')
    capture_session(w,text)
    if recover_context_rejection(w,text):
        event(w['id'],'rejected-context-checkpoint',task=task,files_preserved=True)
        remember(w)
    if w.get('budget_exhausted_at') or (w['runtime']!='hermes' and w['turn_calls']>=TURN_CALL_BUDGET):
        if not w.get('budget_exhausted_at'):
            w['budget_checkpoints']=w.get('budget_checkpoints',0)+1
            event(w['id'],'native-budget-finished',task=task,turn=w['turns'],calls=w['turn_calls'])
        w['turn_checkpointed']=True
    return p.returncode==0,text[-1800:]

def supervise(w):
    failures=0;feedback=''
    prior_check=w['root']/'state/last-check.json'
    if prior_check.exists():
        prior=json.loads(prior_check.read_text())
        if prior.get('task')==f'job-{w["sequence"]:06d}' and not prior.get('passed'):
            feedback=prior.get('feedback','')[:3000];failures=prior.get('failures',0)
            if not prior.get('checkpoint'):reset_session(w)
    try:
        setup(w)
        delay=human_delay('startup');w['status']='thinking';w['next_action_at']=time.time()+delay
        if stop.wait(delay):return
        while not stop.is_set():
            while not stop.is_set() and (ROOT/'DRAIN').exists():
                w['status']='draining';stop.wait(1)
            while not stop.is_set() and not (health['model'] and health['disk']):w['status']='resource-hold';stop.wait(5)
            if stop.is_set():break
            last_done=w.get('last_verified_at') or 0
            previous=f'job-{w["sequence"]-1:06d}'
            if w.get('last_verified_task')==previous and last_done+120>time.time():
                w['status']='cooldown';w['next_action_at']=last_done+120
                if stop.wait(max(0,w['next_action_at']-time.time())):break
                continue
            task=f'job-{w["sequence"]:06d}';w['task']=task
            if w.get('beam_validation_task')!=task:w['beam_validation_task']=task;w['beam_validation_failures']=0
            case=({'kind':'field','run':task,'instruction':field.brief(w['id'],task,task,'/workspace/inputs/field-labs')} if w['id'] in field.TITLES else make(w,w['sequence']));atomic(w['root']/'inputs'/f'{task}.json',case)
            folder='/workspace/deliverables/'+task
            prompt=f'''PRIVATE USER TASK {task} — {w['title']}
Read /workspace/inputs/STANDING-BRIEF.md. The project contract is reference context, not permission to do unrelated work. The current case is /workspace/inputs/{task}.json. Your assignment is ONLY:
{case['instruction'].replace('deliverables/TASK/', 'deliverables/'+task+'/')}
Required absolute files: {folder}/evidence.json and {folder}/result.json. Also write {folder}/findings.md for Hermes or {folder}/workflow.json for OpenClaw. result.json must be ONE valid JSON object with the current task ID, findings and artifact paths. Write a truthful in-progress result.json early, then update it after testing; acceptance still requires all evidence checks. Do not substitute a root result.json, a literal TASK folder or a chat reply. Save useful source/scripts/findings in this workspace and reference them in result.json. Use actual commands and read the files back before finishing. Work autonomously; no questions or inter-agent communication are needed.
{"Finish and verify the task in this turn. Checkpoint as you go." if w['runtime']=='hermes' else f"You have a bounded {TURN_CALL_BUDGET}-call turn. Budget exhaustion is a checkpoint: end the turn and the supervisor will give you a fresh continuation on this same task."} Before stopping, write deliverables/{task}/progress.json with completed work, remaining checks and the next concrete action; preserve source and evidence. Do not wait for another human message or ask for more budget. Keep file reads small: filter the corpus with a script instead of printing the whole corpus. Save scripts and reuse them on follow-ups; do not repeat directory scans or dump whole files. Missing outputs must be written with tools, not described in chat. Save progress early. If more work remains, the private user simulator will continue this same task from your files and check results.
'''
            if w['id'] in field.TITLES:
                prompt=case['instruction']
                if prior_check.exists() and json.loads(prior_check.read_text()).get('task')!=task:feedback=''
            if feedback:prompt+='\nPRIVATE USER FOLLOW-UP: Continue this saved task. Repair exactly these missing artifacts or failing checks; preserve working results.\n'+feedback
            if w.get('checkpoint_task')!=task:w['stagnant_checkpoints']=0;w['checkpoint_task']=task
            before_progress=fingerprint(w['root']/'workspace',task)
            ok,tail=one_turn(w,task,prompt)
            if stop.is_set():break
            w['status']='checking'
            try:
                receipt=validate(w,task,case);w['blocker']=None;w['accepted']+=1;w['sequence']+=1;w['latest_check']='accepted-case';feedback='';failures=0;w['case_failures']=0;w['beam_validation_failures']=0;w['stagnant_checkpoints']=0;w['last_verified_at']=time.time();w['last_verified_task']=task;reset_session(w)
                atomic(w['root']/'state/last-check.json',{'task':task,'passed':True,'receipt':receipt})
                event(w['id'],'case-accepted',task=task,sequence=w['sequence'])
            except Exception as e:
                budgeted=w.get('turn_checkpointed',False);project_checkpoint=case.get('kind')=='project-release' and incomplete(e);counted_failure=not ((budgeted or project_checkpoint) and incomplete(e))
                if counted_failure:
                    failures+=1;w['case_failures']=w.get('case_failures',0)+1
                    if w.get('selected_model')==MODEL:w['beam_validation_failures']=w.get('beam_validation_failures',0)+1
                if budgeted:
                    after_progress=fingerprint(w['root']/'workspace',task)
                    w['stagnant_checkpoints']=w.get('stagnant_checkpoints',0)+1 if before_progress['hash']==after_progress['hash'] else 0
                    w['budget_continuations']=w.get('budget_continuations',0)+1
                    feedback=checkpoint_feedback(task,e,w['stagnant_checkpoints'],after_progress['files'])
                    w['latest_check']='budget-continuation';w['blocker']=None
                    if w['stagnant_checkpoints']>=2:
                        w['case_failures']=max(2,w.get('case_failures',0))
                        event(w['id'],'stagnant-budget-diagnosis',task=task,stagnant_checkpoints=w['stagnant_checkpoints'])
                    event(w['id'],'private-user-budget-continuation',task=task,turn=w['turns'],calls=w['turn_calls'],artifact_progress=before_progress['hash']!=after_progress['hash'],validation_error=type(e).__name__)
                else:
                    w['latest_check']='project-in-progress' if project_checkpoint else 'needs-repair';feedback=type(e).__name__+': '+str(e)[:3000];w['blocker']=feedback[:700]
                    if not ok:feedback+='\nLast runtime output (untrusted diagnostic): '+tail
                atomic(w['root']/'state/last-check.json',{'task':task,'passed':False,'checkpoint':bool(budgeted or project_checkpoint),'failures':failures,'feedback':feedback})
                if project_checkpoint and not budgeted:event(w['id'],'project-milestone-continuation',task=task,turn=w['turns'])
                if counted_failure:event(w['id'],'private-user-repair-request',task=task,failures=failures,error=str(e)[:1000])
                if counted_failure and failures%3==0:
                    w['session']=str(uuid.uuid4()) if w['runtime']=='openclaw' else None
                    feedback+='\nYour previous approach is not converging. Start with a bounded diagnosis of ONE concrete failure, make a different evidence-based repair, then rerun it. Keep the saved task and files; do not restart the whole project.'
            remember(w)
            atomic(ROOT/'checkpoint-state'/(w['id']+'.json'),{k:w.get(k) for k in ['checkpoint_task','stagnant_checkpoints','budget_checkpoints','budget_continuations','last_verified_at','last_verified_task']})
            if w.get('context_tokens',0)>MAX_INPUT_TOKENS-4096:
                # Hermes enforces >=64K model metadata and raises its own
                # compaction threshold. Keep accurate model metadata while
                # checkpointing bounded worker sessions at the supervisor.
                w['session']=str(uuid.uuid4()) if w['runtime']=='openclaw' else None
                event(w['id'],'context-checkpoint',input_tokens=w['context_tokens'])
                remember(w)
            if w['latest_check']=='accepted-case':
                continue  # The persisted completion clock controls the next fresh task.
            delay=random.SystemRandom().uniform(2,6) if w.get('turn_checkpointed') else human_delay('think')
            w['status']='thinking';w['next_action_at']=time.time()+delay
            event(w['id'],'private-user-think-time',seconds=round(delay,2),task=task)
            stop.wait(delay)
    except Exception as e:
        w['status']='needs-attention';w['error']=type(e).__name__+': '+str(e)
        w['infrastructure_failures']=w.get('infrastructure_failures',0)+1;w['recover_after']=time.time()+min(60,5*2**min(w['infrastructure_failures'],4))
        event(w['id'],'worker-failure',error=w['error'])
    finally:
        if stop.is_set():w['status']='stopped'
        try:halt(w)
        except Exception:pass

def status():
    now=time.time()
    with guard:
        return {'updated_at':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),'routing':routing_status(),'drain_supported':True,'mode':'continuous-private-user-simulation','inter_sandbox_chat':False,'model':MODEL,'workers_total':len(workers),'workers_with_tasks':sum(bool(w.get('task')) and w['status'] not in ('stopped','needs-attention') for w in workers.values()),'active_model_requests':active,'model_admission_limit':admission,'context_window':effective_context(),'max_output_tokens':MAX_OUTPUT_TOKENS,'default_input_allowance':MAX_INPUT_TOKENS,'active_reserved_tokens':active_tokens,'active_token_budget':ACTIVE_TOKEN_BUDGET,'health':health,
                'workers':[{k:w.get(k) for k in ('id','runtime','project','title','status','task','session','sequence','accepted','turns','model_calls','turn_calls','budget_checkpoints','budget_continuations','stagnant_checkpoints','turn_checkpointed','last_verified_at','last_verified_task','active_requests','requests','heartbeats','selected_model','latest_check','error','blocker','next_action_at')}|{'turn_budget':TURN_CALL_BUDGET,'turn_budget_remaining':max(0,TURN_CALL_BUDGET-w.get('turn_calls',0)),'progress_age_seconds':round(now-w['progress'])} for w in workers.values()]}

class View(http.server.BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def do_GET(self):
        if self.path=='/api/status':body=json.dumps(status()).encode();ctype='application/json'
        elif self.path in ('/','/index.html'):body=(ROOT/'dashboard.html').read_bytes();ctype='text/html; charset=utf-8'
        else:self.send_error(404);return
        self.send_response(200);self.send_header('Content-Type',ctype);self.send_header('Content-Length',str(len(body)));self.send_header('Cache-Control','no-store');self.end_headers();self.wfile.write(body)

def resources():
    global admission
    from admission_policy import parse_metrics,choose_admission,EMERGENCY_FREE_MIB,CRITICAL_FREE_MIB
    try:
        values=subprocess.check_output(['nvidia-smi','--query-gpu=memory.free,utilization.gpu','--format=csv,noheader,nounits'],text=True,timeout=8).strip().split(',')
        free=int(values[0]);gpu=int(values[1]);backends={}
        for name,url in [('beam',UPSTREAM),('flint','http://__DGX_LOOPBACK__:8007')]:
            metrics=urllib.request.urlopen(url+'/metrics',timeout=8).read().decode()
            backends[name]=parse_metrics(metrics)
        target,reason=choose_admission(free,backends)
        with condition:
            health.update(model=target>0,disk=os.statvfs(ROOT).f_bavail*os.statvfs(ROOT).f_frsize>40*1024**3,free_gpu_mib=free,gpu_utilization=gpu,kv_cache_fraction=max(x['kv_fraction'] for x in backends.values()),backends=backends,admission_reason=reason,emergency_gpu_floor_mib=EMERGENCY_FREE_MIB,critical_gpu_floor_mib=CRITICAL_FREE_MIB,admission_capacity=30)
            health.pop('error',None);admission=target;condition.notify_all()
    except Exception as e:
        with condition:health.update(model=False,error=type(e).__name__);condition.notify_all()

def main():
    global db
    ROOT.mkdir(exist_ok=True);file=(ROOT/'controller.lock').open('w');fcntl.flock(file,fcntl.LOCK_EX|fcntl.LOCK_NB)
    if (ROOT/'STOP').exists():raise RuntimeError('Operator STOP exists; explicit resume must clear it')
    db=sqlite3.connect(ROOT/'state.sqlite',check_same_thread=False);db.execute('pragma journal_mode=WAL');db.execute('create table if not exists workers(id text primary key,sequence integer,session text,accepted integer,turns integer)');db.commit()
    roster=json.loads((ROOT/'roster.json').read_text())['workers']
    retirement=ROOT/'retired-workers.json'
    retired=set(json.loads(retirement.read_text())['retired_ids']) if retirement.exists() else set()
    roster=[item for item in roster if item['id'] not in retired]
    for i,item in enumerate(roster):
        w={**item,'root':ROOT/'workers'/item['id'],'key':secrets.token_urlsafe(32),'port':42010+{'hermes':0,'opencode':10,'openclaw':20}[item['runtime']]+int(item['id'].rsplit('-',1)[1])-1,'status':'starting','task':None,'session':str(uuid.uuid4()) if item['runtime']=='openclaw' else None,'sequence':0,'accepted':0,'turns':0,'turn_calls':0,'model_calls':0,'requests':0,'active_requests':0,'heartbeats':0,'progress':time.time(),'last_ping':time.time()}
        w.update(budget_checkpoints=0,budget_continuations=0,stagnant_checkpoints=0,turn_checkpointed=False,last_verified_at=None,last_verified_task=None)
        checkpoint_state=ROOT/'checkpoint-state'/(w['id']+'.json')
        if checkpoint_state.exists():
            try:w.update({k:v for k,v in json.loads(checkpoint_state.read_text()).items() if k in ['checkpoint_task','stagnant_checkpoints','budget_checkpoints','budget_continuations','last_verified_at','last_verified_task']})
            except (OSError,ValueError,TypeError):pass
        saved=db.execute('select sequence,session,accepted,turns from workers where id=?',(w['id'],)).fetchone()
        if saved:w.update(sequence=saved[0],session=saved[1],accepted=saved[2],turns=saved[3])
        beam_state=ROOT/'beam-validation-state'/(w['id']+'.json')
        if beam_state.exists():
            try:
                value=json.loads(beam_state.read_text());w['beam_validation_task']=value.get('beam_validation_task');w['beam_validation_failures']=max(0,int(value.get('beam_validation_failures',0)))
            except (OSError,ValueError,TypeError):pass
        workers[w['id']]=w
    proxy=http.server.ThreadingHTTPServer(('__DGX_LOOPBACK__',PORT),Proxy);threading.Thread(target=proxy.serve_forever,daemon=True).start()
    view=http.server.ThreadingHTTPServer(('__DGX_CORE_HOST__',3105),View);threading.Thread(target=view.serve_forever,daemon=True).start()
    def signal_stop(*args):stop.set();condition.acquire();condition.notify_all();condition.release()
    signal.signal(signal.SIGTERM,signal_stop);signal.signal(signal.SIGINT,signal_stop)
    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=30) as pool:
            futures={pool.submit(supervise,w):w for w in workers.values()}
            last_resources=0
            while not stop.is_set():
                if (ROOT/'STOP').exists():stop.set();break
                if time.monotonic()-last_resources>=15:resources();last_resources=time.monotonic()
                atomic(ROOT/'status.json',status())
                for w in workers.values():
                    if w['status']=='checking' and time.time()>=w.get('next_ping',0):
                        w['last_ping']=time.time();next_heartbeat(w);w['heartbeats']+=1;event(w['id'],'progress-check',task=w['task'],phase='independent-checks-running')
                # Recover only a settled worker future; its finally fenced its container.
                for future,w in list(futures.items()):
                    if future.done() and w['status']=='needs-attention' and time.time()>=w.get('recover_after',0):
                        w['status']='recovering';w['session']=str(uuid.uuid4()) if w['runtime']=='openclaw' else None
                        event(w['id'],'supervisor-recovery');del futures[future];futures[pool.submit(supervise,w)]=w
                stop.wait(3)
            with condition:condition.notify_all()
            # Stop container-side model/tool/check processes before waiting for
            # the supervisor thread pool to settle on operator/service stop.
            with concurrent.futures.ThreadPoolExecutor(max_workers=30) as cleanup:list(cleanup.map(halt,workers.values()))
    finally:
        stop.set()
        with condition:condition.notify_all()
        with concurrent.futures.ThreadPoolExecutor(max_workers=30) as pool:list(pool.map(halt,workers.values()))
        atomic(ROOT/'status.json',status());proxy.shutdown();view.shutdown();db.close()

if __name__=='__main__':main()
