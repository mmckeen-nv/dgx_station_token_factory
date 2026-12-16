"""Airfoil worker. Docker has no network, host access, GPUs or model credentials."""
import fcntl, http.server, json, os, socketserver, subprocess, sys, threading, time
from pathlib import Path

ROOT=Path(__file__).resolve().parent
sys.path[:0]=[str(ROOT.parent/p) for p in ('flint-beam-routing-20261027','autonomous-fleet-20261027')]
from context_budget import admit,ContextBudgetError
from routed_transport import open_request,BEAM
from stream_events import StreamEvents

NAME='station-airfoil'
STOP=ROOT.parent/'autonomous-fleet-20261027/STOP'
endpoint=ROOT/'broker/model.sock'
lock=threading.Lock()

class Gateway(http.server.BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def do_POST(self):
        if self.path!='/v1/chat/completions':return self.send_error(404)
        if STOP.exists():return self.send_error(503,'Paused')
        if not lock.acquire(False):return self.send_error(409,'Busy')
        sent=False
        events=StreamEvents('cfd-01')
        try:
            size=int(self.headers.get('Content-Length',0))
            if not 0<size<=8388608:return self.send_error(413)
            data=json.loads(self.rfile.read(size))
            data.update(model=BEAM,max_tokens=min(32768,int(data.pop('max_completion_tokens',0) or data.get('max_tokens') or 32768)))
            if data.get('stream'):data['stream_options']={'include_usage':True}
            count=admit(data)
            events.received(data)
            with open_request(dict(id='cfd-01',task='airfoil',case_failures=0),data,count,telemetry=events) as response:
                self.send_response(200)
                self.send_header('Content-Type',response.headers.get('Content-Type','application/json'))
                self.end_headers()
                sent=True
                if data.get('stream'):
                    for line in response:
                        self.wfile.write(line)
                        if line.startswith(b'data: ') and line.strip()!=b'data: [DONE]':
                            events.delivered(json.loads(line[6:]))
                else:
                    raw=response.read()
                    self.wfile.write(raw)
                    events.delivered(json.loads(raw))
        except Exception as exc:
            print('Model request:',type(exc).__name__,str(exc)[:160],flush=True)
            if not sent:self.send_error(400 if isinstance(exc,ContextBudgetError) else 503)
        finally:
            lock.release()
            events.close()

def status(state,turn):
    p=ROOT/'status.tmp'
    p.write_text(json.dumps(dict(status=state,turns=turn,updated=time.time())))
    p.replace(ROOT/'status.json')

def main():
    guard=(ROOT/'owner.lock').open('w')
    fcntl.flock(guard,fcntl.LOCK_EX|fcntl.LOCK_NB)
    os.umask(0o077)
    for d in ('workspace','broker','state/hermes','state/home'):
        (ROOT/d).mkdir(exist_ok=True,parents=True)
    config={'model':{'provider':'custom','default':BEAM,'base_url':'http://__DGX_LOOPBACK__:18111/v1','api_key':'socket-only','context_length':131072,'max_tokens':32768},'terminal':{'backend':'local','cwd':'/workspace'},'agent':{'max_turns':2**63-1,'reasoning_effort':'low','api_max_retries':1,'verify_on_stop':False}}
    (ROOT/'state/hermes/config.yaml').write_text(json.dumps(config))
    endpoint.unlink(missing_ok=True)
    server=socketserver.ThreadingUnixStreamServer(str(endpoint),Gateway)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    bridge=subprocess.Popen([sys.executable,str(ROOT/'tools/bridge.py'),str(ROOT/'state/dashboard.sock')])
    mounts=[]
    for name,dest,mode in [('workspace','/workspace','rw'),('state','/state','rw'),('broker','/broker','ro'),('reference','/reference','ro'),('tools','/lab','ro')]:
        mounts+=['-v',f'{ROOT/name}:{dest}:{mode}']
    subprocess.run(['docker','run','--rm','--init','-d','--name',NAME,'--network=none','--cap-drop=ALL','--security-opt=no-new-privileges','--user',f'{os.getuid()}:{os.getgid()}','--cpus=4','--memory=10g','--pids-limit=384','--shm-size=512m','-w','/workspace',*mounts,'-e','HOME=/state/home','-e','HERMES_HOME=/state/hermes','-e','LIBGL_ALWAYS_SOFTWARE=1','-e','LP_NUM_THREADS=4','-e','VTK_SMP_MAX_THREADS=4','-e','OMP_NUM_THREADS=4','-e','OPENBLAS_NUM_THREADS=1','-e','NVIDIA_VISIBLE_DEVICES=void','--entrypoint','/usr/bin/python3','swarm/airfoil-cpu:pv','/lab/bridge.py'],check=True)
    cmd=['docker','exec',NAME,'hermes']
    dashboard=subprocess.Popen(cmd+['dashboard','--host','__DGX_LOOPBACK__','--port','43206','--skip-build','--no-open','--isolated'])
    turn=json.loads((ROOT/'status.json').read_text())['turns'] if (ROOT/'status.json').exists() else 0
    while True:
        if dashboard.poll()!=None or bridge.poll()!=None:raise RuntimeError('Airfoil session ended')
        if STOP.exists():
            status('paused',turn)
            time.sleep(2)
            continue
        turn+=1
        status('starting',turn)
        with (ROOT/f'turn-{turn%3}.log').open('w') as log:
            p=subprocess.Popen(cmd+['chat','--provider','custom','--model',BEAM,'--ignore-rules','--yolo','--toolsets','terminal,file','--max-turns',str(2**63-1),'--source','tool','-Q','-q',(ROOT/'brief.txt').read_text()],stdout=log,stderr=subprocess.STDOUT)
            while p.poll() is None:
                if STOP.exists():return
                if dashboard.poll()!=None or bridge.poll()!=None:raise RuntimeError('Airfoil session ended')
                status('working',turn)
                time.sleep(3)
        state='cooldown' if p.returncode==0 else 'blocked'
        for _ in range(40 if state=='cooldown' else 10):
            status(state,turn)
            time.sleep(3)
            if STOP.exists():break

if __name__=='__main__':main()
