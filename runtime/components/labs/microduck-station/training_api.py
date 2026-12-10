"""A narrow, authenticated local MicroDuck job interface; never accepts shell commands."""
from pathlib import Path
import http.server,json,subprocess,threading,time,secrets,os,signal,shutil,uuid,fcntl,re
ROOT=Path('__DGX_LINUX_HOME__/work/isaac-microduck-20261028');REPO=ROOT/'IsaacLab';jobs=ROOT/'jobs';jobs.mkdir(exist_ok=True);guard=threading.Lock();active=None
KEY=json.loads(Path('__DGX_LINUX_HOME__/work/vm-workloads-20261028/model-tokens.json').read_text())['04']
def gpu():
 text=subprocess.check_output(['nvidia-smi','--query-gpu=memory.free','--format=csv,noheader,nounits'],text=True,timeout=5);return int(text.strip().splitlines()[0])
def snapshot():
 paths=sorted(jobs.glob('*/status.json'));latest=json.loads(paths[-1].read_text()) if paths else None
 if latest:
  log=jobs/latest['id']/'train.log'
  if log.exists():
   text=log.read_text(errors='replace')[-20000:];iterations=re.findall(r'Learning iteration\s+(\d+)',text);rewards=re.findall(r'Mean reward:\s*([-+0-9.e]+)',text)
   latest['iteration']=int(iterations[-1]) if iterations else None;latest['mean_reward']=float(rewards[-1]) if rewards else None;latest['log_tail']=text[-2000:]
 setup=ROOT/'setup.log';tail=setup.read_text(errors='replace')[-1500:] if setup.exists() else ''
 return {'backend':'Isaac Lab / Newton / CUDA','source_commit':'210ee799cf32185fae48f3207a71310a2532bd2a','ready':(ROOT/'ready.json').exists(),'active':active,'latest':latest,'gpu_free_mib':gpu(),'setup_tail':tail if not (ROOT/'ready.json').exists() else None}
def save(folder,d):
 tmp=folder/'status.tmp';tmp.write_text(json.dumps(d,indent=2));tmp.replace(folder/'status.json')
def run(folder,params,controller):
 global active
 d={'id':folder.name,'controller':controller,'params':params,'state':'starting','started_at':time.time(),'training':True};save(folder,d);log=(folder/'train.log').open('a');p=None
 try:
  if (ROOT/'STOP').exists():raise RuntimeError('Operator STOP')
  if gpu()<24576:raise RuntimeError('Insufficient GPU headroom; need 24 GiB free')
  if shutil.disk_usage(ROOT).free<25*1024**3:raise RuntimeError('Insufficient training disk headroom')
  task='IsaacContrib-Velocity-'+('Rough' if params['task']=='rough' else 'Flat')+'-MicroDuck'
  args=[str(ROOT/'tools/bin/uv'),'run','--frozen','python',str(ROOT/'source/guarded_train.py'),'--rl_library','rsl_rl','--task',task,'--num_envs',str(params['envs']),'--max_iterations',str(params['iterations']),'--seed',str(params['seed']),'--device','cuda:0','--run_name',folder.name,'--logger','tensorboard','agent.save_interval=25']
  env=dict(os.environ,UV_CACHE_DIR=str(ROOT/'cache'),UV_HTTP_TIMEOUT='600',CUDA_VISIBLE_DEVICES='0',OMP_NUM_THREADS='4',OPENBLAS_NUM_THREADS='4',WANDB_MODE='disabled');p=subprocess.Popen(args,cwd=REPO,env=env,stdout=log,stderr=subprocess.STDOUT,start_new_session=True);d.update(pid=p.pid,state='training',command=args);save(folder,d);start=time.monotonic();reason=None
  while p.poll() is None:
   used=0
   out=subprocess.check_output(['nvidia-smi','--query-compute-apps=pid,used_memory','--format=csv,noheader,nounits'],text=True,timeout=5)
   for row in out.splitlines():
    try:
     pid,memory=row.split(',');pid=int(pid);memory=int(memory.strip())
     if os.getpgid(pid)==p.pid:used+=memory
    except (ValueError,ProcessLookupError,PermissionError):pass
   free=gpu();d.update(gpu_used_mib=used,gpu_free_mib=free,updated_at=time.time());save(folder,d)
   if free<16384:reason='GPU free-memory floor reached'
   if used>16384:reason='Owned training process exceeded 16 GiB VRAM budget'
   if time.monotonic()-start>1800:reason='Bounded 30-minute run limit reached'
   if (ROOT/'STOP').exists() or (folder/'STOP').exists():reason='Operator STOP'
   if reason:
    os.killpg(p.pid,signal.SIGINT)
    try:p.wait(timeout=20)
    except subprocess.TimeoutExpired:os.killpg(p.pid,signal.SIGTERM);p.wait(timeout=10)
    break
   time.sleep(2)
  d.update(state='complete' if p.returncode==0 and not reason else 'stopped' if reason else 'failed',returncode=p.returncode,reason=reason,finished_at=time.time())
  candidates=[x for x in (REPO/'logs').rglob('model_*.pt') if x.stat().st_mtime>d['started_at']-2] if (REPO/'logs').exists() else []
  d['checkpoints']=[str(x) for x in sorted(candidates,key=lambda f:f.stat().st_mtime)];d['log_tail']=(folder/'train.log').read_text(errors='replace')[-2500:];save(folder,d)
 except Exception as e:d.update(state='failed',error=str(e)[:300],finished_at=time.time());save(folder,d)
 finally:
  log.close()
  with guard:active=None
class Server(http.server.ThreadingHTTPServer):daemon_threads=True
class Handler(http.server.BaseHTTPRequestHandler):
 def log_message(self,*args):pass
 def auth(self):return secrets.compare_digest(self.headers.get('Authorization','').removeprefix('Bearer '),KEY)
 def reply(self,code,data):
  body=json.dumps(data).encode();self.send_response(code);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
 def do_GET(self):
  if not self.auth():self.reply(401,{'error':'Unauthorized'});return
  if self.path!='/status':self.reply(404,{'error':'Unknown endpoint'});return
  self.reply(200,snapshot())
 def do_POST(self):
  global active
  if not self.auth():self.reply(401,{'error':'Unauthorized'});return
  if self.path!='/start':self.reply(404,{'error':'Unknown endpoint'});return
  try:
   size=int(self.headers.get('Content-Length','0'));assert 0<size<4096;data=json.loads(self.rfile.read(size));params={'task':data.get('task','flat'),'envs':int(data.get('envs',64)),'iterations':int(data.get('iterations',5)),'seed':int(data.get('seed',42))};assert params['task'] in ('flat','rough');assert params['envs'] in (64,128,256);assert 5<=params['iterations']<=2000;assert 0<=params['seed']<2147483647
  except (AssertionError,ValueError,TypeError):self.reply(400,{'error':'Invalid bounded MicroDuck parameters'});return
  with guard:
   if not (ROOT/'ready.json').exists():self.reply(409,{'error':'Isaac Lab environment is installing'});return
   if active:self.reply(409,{'error':'A training job is already active','job':active});return
   if (ROOT/'STOP').exists():self.reply(409,{'error':'Operator STOP'});return
   active=time.strftime('%Y%m%dT%H%M%SZ',time.gmtime())+'-'+uuid.uuid4().hex[:6];folder=jobs/active;folder.mkdir();job=active
  threading.Thread(target=run,args=(folder,params,'hermes-ubuntu-04'),daemon=True).start();self.reply(202,{'job':job,'params':params})
if __name__=='__main__':
 lock=(ROOT/'api.lock').open('w');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB);Server(('__DGX_LOOPBACK__',41084),Handler).serve_forever()
