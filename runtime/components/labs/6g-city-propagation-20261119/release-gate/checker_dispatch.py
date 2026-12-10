"""Exact host-check dispatcher. Other Python invocations delegate unchanged."""
import datetime,hashlib,json,os,pathlib,signal,subprocess,sys,threading
REAL='/opt/hermes/.venv/bin/python.radio-original'
ORIGINAL='/opt/hermes/.venv/bin/python'
TRUSTED_SCRIPT_SHA='ca1652b0145fdcbfcf677b10ab45efb72faf851bdf6f480f15315d557b4351f8'
ROOT=pathlib.Path('/opt/swarm-radio-validation')
FEEDBACK_PATH=pathlib.Path('/state/radio-gate-last.json')

def candidate(args,env,cwd):
 return args==['-'] and env.get('OMP_NUM_THREADS')=='2' and env.get('OPENBLAS_NUM_THREADS')=='2' and pathlib.Path(cwd).parent==pathlib.Path('/workspace/deliverables') and __import__('re').fullmatch(r'job-\d{6}',pathlib.Path(cwd).name)
def delegate(args,prefix=None):
 if prefix is None:os.execv(REAL,[ORIGINAL,*args])
 child=subprocess.Popen([ORIGINAL,*args],executable=REAL,stdin=subprocess.PIPE)
 def pump():
  try:
   child.stdin.write(prefix)
   while block:=sys.stdin.buffer.read(65536):child.stdin.write(block)
   child.stdin.close()
  except (BrokenPipeError,OSError):pass
 thread=threading.Thread(target=pump,daemon=True);thread.start()
 def forward(signum,frame):
  if child.poll() is None:child.send_signal(signum)
 for signum in [signal.SIGTERM,signal.SIGINT,signal.SIGHUP]:signal.signal(signum,forward)
 rc=child.wait()
 if rc<0:
  signal.signal(-rc,signal.SIG_DFL);os.kill(os.getpid(),-rc)
 return rc

def main():
 args=sys.argv[1:]
 if not candidate(args,os.environ,os.getcwd()):return delegate(args)
 prefix=sys.stdin.buffer.read(65537)
 if len(prefix)>65536 or hashlib.sha256(prefix).hexdigest()!=TRUSTED_SCRIPT_SHA:return delegate(args,prefix)
 # The exact fixed host verification script is trusted. Worker-selected scripts
 # never enter this branch, even if they contain a similar marker.
 sys.path.insert(0,str(ROOT));from radio_release_gate import check
 feedback={'worker':'opencode-05','task':pathlib.Path.cwd().name,'time_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'gate':'independent-radio-v1'}
 try:
  gate=ROOT/'placement_release_gate.py'
  if gate.is_file():
   from placement_release_gate import requested, check as placement_check
   if requested(pathlib.Path.cwd()):
    feedback['gate']='independent-radio-placement-v1';check=placement_check
  feedback.update(passed=True,receipt=check(pathlib.Path.cwd()))
 except Exception as e:
  feedback.update(passed=False,error=f'{type(e).__name__}: {str(e)[:1800]}')
 dest=FEEDBACK_PATH;temp=dest.with_suffix('.tmp');temp.write_text(json.dumps(feedback,indent=2)+'\n');os.replace(temp,dest)
 if not feedback['passed']:
  print('RADIO_GATE_FAILED: '+feedback['error'],file=sys.stderr);print('Read /state/radio-gate-last.json; repair evidence through your existing supervisor. Do not fabricate observations or start another turn.',file=sys.stderr);return 1
 return delegate(args,prefix)
if __name__=='__main__':raise SystemExit(main())
