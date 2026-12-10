"""Bounded CPU forecast jobs owned by the existing Windows-01 worker.

This runs simulations, never agent turns and never automatic commissioning.
"""
from contextlib import contextmanager
import errno
import hashlib
import importlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import uuid

STATE=Path('/home/worker/factory-state')
WORK=Path('/workspace/deliverables/job-900001/automotive-factory')
ROOT=STATE/'factory-forecast-jobs'
ACTIVE={'queued','running'}
MAX_WALL_SECONDS=1800
MAX_RETAINED=4
STARTUP_GRACE_SECONDS=60
AUTH_READ_RETRY_SECONDS=0.75
AUTH_READ_RETRY_INTERVAL=0.05


class Held(RuntimeError):pass


def sha(data):return hashlib.sha256(data).hexdigest()


def write(path,data):
    raw=data if isinstance(data,bytes) else json.dumps(data,indent=2,allow_nan=False).encode()
    temp=path.with_name(path.name+'.'+uuid.uuid4().hex+'.tmp')
    with temp.open('wb') as out:out.write(raw);out.flush();os.fsync(out.fileno())
    os.replace(temp,path)


@contextmanager
def lock():
    ROOT.mkdir(parents=True,exist_ok=True)
    with (ROOT/'submit.lock').open('a+b') as handle:
        if not handle.tell():handle.write(b'0');handle.flush()
        handle.seek(0)
        if os.name=='nt':
            import msvcrt
            msvcrt.locking(handle.fileno(),msvcrt.LK_NBLCK,1)
        else:
            import fcntl
            fcntl.flock(handle,fcntl.LOCK_EX)
        try:yield
        finally:
            handle.seek(0)
            if os.name=='nt':msvcrt.locking(handle.fileno(),msvcrt.LK_UNLCK,1)
            else:fcntl.flock(handle,fcntl.LOCK_UN)


def identity(pid):
    """Return a process-start identity; never signal a PID to test existence."""
    if os.name=='nt':
        import ctypes
        from ctypes import wintypes
        kernel=ctypes.WinDLL('kernel32',use_last_error=True)
        kernel.OpenProcess.argtypes=[wintypes.DWORD,wintypes.BOOL,wintypes.DWORD]
        kernel.OpenProcess.restype=wintypes.HANDLE
        kernel.CloseHandle.argtypes=[wintypes.HANDLE]
        kernel.GetExitCodeProcess.argtypes=[wintypes.HANDLE,ctypes.POINTER(wintypes.DWORD)]
        kernel.GetProcessTimes.argtypes=[wintypes.HANDLE]+[ctypes.POINTER(wintypes.FILETIME)]*4
        handle=kernel.OpenProcess(0x1000,False,int(pid))
        if not handle:return None
        try:
            exit_code=wintypes.DWORD();times=[wintypes.FILETIME() for _ in range(4)]
            if not kernel.GetExitCodeProcess(handle,ctypes.byref(exit_code)) or exit_code.value!=259:return None
            if not kernel.GetProcessTimes(handle,*[ctypes.byref(v) for v in times]):raise OSError('Cannot read process creation time')
            return str((times[0].dwHighDateTime<<32)|times[0].dwLowDateTime)
        finally:kernel.CloseHandle(handle)
    proc=Path('/proc')/str(pid)/'stat'
    if proc.is_file():
        parts=proc.read_text().rsplit(')',1)[1].split()
        return None if parts[0]=='Z' else parts[19]
    p=subprocess.run(['ps','-p',str(pid),'-o','lstart=','-o','stat='],capture_output=True,text=True,timeout=5)
    return p.stdout.strip() if p.returncode==0 and p.stdout.strip() and 'Z' not in p.stdout.split()[-1] else None


def authorized(reset_generation=None):
    # Windows readers can briefly collide with the supervisor's control writes
    # or replacement. Retry the entire fresh read, never cached permission. A
    # valid pause, stale control, wrong worker or reset still stops immediately.
    deadline=time.monotonic()+AUTH_READ_RETRY_SECONDS
    while True:
        filename='control.json'
        try:
            ctl=json.loads((Path("/run/factory-control")/filename).read_text(encoding='utf-8-sig'))
            if (not isinstance(ctl,dict) or not ctl.get('enabled') or ctl.get('human_control')
                    or type(ctl.get('updated_at')) not in (int,float)
                    or not math.isfinite(ctl['updated_at']) or time.time()-ctl['updated_at']>60):
                raise Held('Worker paused, manual control or stale control; forecast stopped without applying anything')
            filename='worker.json'
            worker=json.loads((Path("/run/factory-control")/filename).read_text(encoding='utf-8-sig'))
            if not isinstance(worker,dict) or worker.get('id')!='windows-01':
                raise Held('Wrong worker; forecast stopped without applying anything')
            filename='reset-complete.json'
            receipt=json.loads((Path("/run/factory-control")/filename).read_text(encoding='utf-8-sig'))
            generation=receipt.get('generation') if isinstance(receipt,dict) else None
            if not isinstance(generation,str) or not generation:
                raise Held('Owned reset receipt has no generation')
            if ctl.get('reset_generation') and ctl['reset_generation']!=generation:
                raise Held('Worker reset is pending; saved forecasts cannot continue')
            if reset_generation is not None and generation!=reset_generation:
                raise Held('Worker reset generation changed; this saved forecast cannot continue')
        except (OSError,json.JSONDecodeError,UnicodeDecodeError) as exc:
            transient=(isinstance(exc,(PermissionError,FileNotFoundError,json.JSONDecodeError,UnicodeDecodeError))
                       or getattr(exc,'errno',None) in (errno.EACCES,errno.EPERM,errno.ENOENT,errno.EBUSY)
                       or getattr(exc,'winerror',None) in (5,32,33))
            remaining=deadline-time.monotonic()
            if not transient or remaining<=0:
                label='Owned reset receipt' if filename=='reset-complete.json' else 'Fresh worker authorization'
                raise Held(label+' unavailable from '+filename+'; forecast stopped without applying anything: '+str(exc)[:250]) from exc
            time.sleep(min(AUTH_READ_RETRY_INTERVAL,remaining))
            continue
        worker['reset_generation']=generation
        return worker


def tool_hashes(folder):
    return {p.name:sha(p.read_bytes()) for p in sorted(folder.glob('*.py')) if '.before' not in p.name}


def load(job_id):
    if not re.fullmatch(r'[0-9a-f]{24}',job_id):raise ValueError('Invalid forecast job ID')
    folder=ROOT/job_id
    if folder.is_symlink():raise ValueError('Forecast job must not be a symlink')
    return folder,json.loads((folder/'job.json').read_text())


def summary(job):
    result={k:job[k] for k in ('job_id','status','candidate_file','candidate_sha256','candidate_layout','recorded_layout',
            'simulation_sources','seconds','created_at','recorded_time','heartbeat_at','progress','process','error','result_file','applied_decision') if k in job}
    result['snapshot_age_wall_seconds']=round(max(0,time.time()-job['created_at']),1)
    result.update(mode='forecast_job',status_command='python __DGX_OPT_ROOT__/lab-tools/automotive-factory/forecast_plan.py --status '+job['job_id'])
    if job['status']=='complete':result['apply_command']='python __DGX_OPT_ROOT__/lab-tools/automotive-factory/forecast_plan.py --apply-job '+job['job_id']+' --max-capital-usd YOUR_CHOSEN_CEILING'
    if job['status'] in ('held','failed'):result['retry_command']='python __DGX_OPT_ROOT__/lab-tools/automotive-factory/forecast_plan.py --retry-job '+job['job_id']
    result['note']='Job state is observed evidence, not a forecast success. No purchase occurs in this background job; review the complete matched result before explicitly applying it.'
    return result


def refresh(folder,job):
    if job['status'] in ACTIVE and time.time()-job.get('heartbeat_at',job['created_at'])>30:
        process=job.get('process')
        if not process and (folder/'launch.json').exists():process=json.loads((folder/'launch.json').read_text())
        if process:
            try:current=identity(process['pid'])
            except OSError:return job
            if current is None or (process.get('start_identity') is not None and current!=process['start_identity']):
                job.update(status='failed',error='Forecast process ended without an atomic completed result; explicit retry required',heartbeat_at=time.time())
                write(folder/'job.json',job)
        elif job['status']=='queued' and time.time()-job.get('heartbeat_at',job['created_at'])>STARTUP_GRACE_SECONDS:
            # No launch receipt exists, so there is no safely identifiable child
            # to retry. Require a new job after checking the process diagnostic.
            job.update(status='failed',launch_unknown=True,error='Forecast launch was interrupted before a process receipt; inspect worker processes before retrying',heartbeat_at=time.time())
            write(folder/'job.json',job)
    return job


def status(job_id):
    folder,job=load(job_id);job=refresh(folder,job);out=summary(job)
    if job['status']=='complete':
        f=importlib.import_module('forecast_plan')
        out['result']=f.forecast_report(json.loads((folder/'result.json').read_text()))
    return out


def active_job():
    if not ROOT.exists():return None
    with lock():
        for path in ROOT.glob('*/job.json'):
            job=refresh(path.parent,json.loads(path.read_text()))
            if job['status'] in ACTIVE:return summary(job)
            if job.get('launch_unknown'):return {**summary(job),'status':'busy','note':'An interrupted launch has no process identity; inspect worker processes before starting another CPU forecast.'}
    return None


def verify_inputs(folder,job):
    for name,digest in job['input_hashes'].items():
        if sha((folder/name).read_bytes())!=digest:raise ValueError('Frozen forecast input changed: '+name)
    if tool_hashes(Path(job['tool_release']))!=job['tool_hashes']:
        raise ValueError('Pinned forecast tool release changed')


def spawn(folder,job):
    authorized(job.get('reset_generation'))
    verify_inputs(folder,job)
    job.update(status='queued',heartbeat_at=time.time(),progress={'phase':'queued','simulated_seconds':0,'total_seconds':job['seconds']*2,'wall_seconds':0})
    job.pop('error',None);job.pop('process',None);write(folder/'job.json',job)
    kwargs={'start_new_session':True} if os.name!='nt' else {'creationflags':subprocess.DETACHED_PROCESS|subprocess.CREATE_NEW_PROCESS_GROUP}
    try:
        with (folder/'worker.log').open('wb') as log:
            child=subprocess.Popen([sys.executable,str(Path(job['tool_release'])/'forecast_jobs.py'),'--run-job',str(folder.resolve())],
                stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,cwd=str(folder.resolve()),close_fds=True,**kwargs)
        # The runner records its own PID/start identity atomically. Never overwrite
        # its running/completed status after a fast subprocess start.
        write(folder/'launch.json',{'pid':child.pid,'start_identity':identity(child.pid),'requested_at':time.time()})
    except Exception as exc:
        job.update(status='failed',error=str(exc)[:1000]);write(folder/'job.json',job);raise
    return summary(job)


def prune():
    finished=[]
    for path in ROOT.iterdir():
        if path.is_dir() and not path.is_symlink() and re.fullmatch(r'[0-9a-f]{24}',path.name):
            try:job=json.loads((path/'job.json').read_text())
            except (OSError,ValueError):continue
            if job['status'] not in ACTIVE:finished.append((job['created_at'],path))
    for _,path in sorted(finished,reverse=True)[MAX_RETAINED:]:
        artifact=WORK/('forecast-job-'+path.name+'.forecast.json')
        if artifact.is_file() and not artifact.is_symlink():artifact.unlink()
        shutil.rmtree(path)


def windows_worker():
    """The owned read-only mount identifies this worker, not its host OS.

    WSL uses the same isolated Windows-01 role. queue() still requires fresh
    authorization, reset generation, live parity and the original path guards.
    """
    try:
        identity=json.loads((Path('/run/factory-control')/'instance.json').read_text(encoding='utf-8-sig'))
        return isinstance(identity,dict) and identity.get('id')=='windows-01'
    except (OSError,ValueError):return False


def queue(source,proposal_bytes,baseline_bytes,snapshot,seconds,*,fresh=False):
    if not windows_worker():raise ValueError('Durable live forecast jobs are scoped to Windows-01')
    source=source.resolve(strict=True)
    if source.parent!=WORK.resolve() or source.suffix.lower()!='.json' or source.is_symlink():raise ValueError('Use a saved candidate JSON in Windows-01 automotive output')
    worker=authorized()
    f=importlib.import_module('forecast_plan');f.ensure_active(snapshot);f.require_live_parity(snapshot)
    if f.digest(f.validate_plan(json.loads(baseline_bytes.decode('utf-8-sig'))))!=snapshot['layout']:
        raise ValueError('Canonical baseline is pending or stale; wait for the host to accept it before forecasting')
    if seconds!=28800:raise ValueError('Durable matched forecasts use the supported eight-hour horizon')
    module_folder=Path(__file__).resolve().parent;hashes=tool_hashes(module_folder)
    key=sha(json.dumps({'candidate':sha(proposal_bytes),'baseline':sha(baseline_bytes),'layout':snapshot['layout'],
                       'revision':snapshot['revision'],'generation':worker.get('reset_generation'),'seconds':seconds,'modules':hashes},sort_keys=True).encode())
    with lock():
        snapshot_bytes=json.dumps(snapshot,separators=(',',':'),sort_keys=True,allow_nan=False).encode()
        existing=[]
        for path in ROOT.glob('*/job.json'):
            try:job=refresh(path.parent,json.loads(path.read_text()))
            except (OSError,ValueError):continue
            existing.append(job)
        for job in sorted(existing,key=lambda v:v['created_at'],reverse=True):
            if job['status'] in ACTIVE:
                out=summary(job)
                if job['request_key']!=key:out.update(status='busy',note='Another owned forecast is already running; poll it rather than launching a duplicate CPU experiment.')
                return out
            if job.get('launch_unknown'):raise ValueError('Unresolved forecast launch identity; inspect worker processes before starting another job')
            if job['request_key']==key and not fresh and job.get('input_hashes',{}).get('snapshot.json')==sha(snapshot_bytes):return status(job['job_id'])
        job_id=uuid.uuid4().hex[:24];folder=ROOT/job_id;folder.mkdir()
        inputs={'candidate.json':proposal_bytes,'baseline.json':baseline_bytes,
                'snapshot.json':snapshot_bytes}
        for name,data in inputs.items():write(folder/name,data)
        job={'job_id':job_id,'status':'queued','created_at':time.time(),'request_key':key,'worker':'windows-01','worker_turn':worker.get('turn'),
             'reset_generation':worker.get('reset_generation'),'candidate_path':str(source),'candidate_file':source.name,'candidate_sha256':sha(proposal_bytes),
             'candidate_layout':f.digest(f.validate_plan(json.loads(proposal_bytes.decode('utf-8-sig')))),
             'recorded_layout':snapshot['layout'],'recorded_time':snapshot['time'],'operator_revision':snapshot['revision'],'seconds':seconds,
             'tool_release':str(module_folder),'tool_hashes':hashes,'simulation_sources':{k:hashes[k] for k in ('engine.py','production_schedule.py')},
             'input_hashes':{name:sha(data) for name,data in inputs.items()}}
        write(folder/'job.json',job);out=spawn(folder,job);prune();return out


def retry(job_id):
    with lock():
        folder,job=load(job_id);job=refresh(folder,job)
        if job['status'] not in ('held','failed'):return summary(job)
        if job.get('launch_unknown'):raise ValueError('Unknown launch identity requires a worker process inspection before retry')
        if tool_hashes(Path(__file__).resolve().parent)!=job['tool_hashes']:
            raise ValueError('Active tool/runtime provenance changed; create a fresh matched forecast instead of retrying this historical job')
        for p in ROOT.glob('*/job.json'):
            other=refresh(p.parent,json.loads(p.read_text()))
            if other['status'] in ACTIVE:return {**summary(other),'status':'busy'}
        return spawn(folder,job)


def apply(job_id,ceiling):
    with lock():
        return _apply_locked(job_id,ceiling)


def _apply_locked(job_id,ceiling):
    if type(ceiling) not in (int,float) or not math.isfinite(ceiling) or ceiling<0:raise ValueError('Explicit finite nonnegative capital ceiling required')
    folder,job=load(job_id)
    if job['status']!='complete':raise ValueError('Only an atomically completed matched forecast can be applied')
    authorized(job.get('reset_generation'));verify_inputs(folder,job)
    current=tool_hashes(Path(__file__).resolve().parent)
    if any(current.get(name)!=job['tool_hashes'].get(name) for name in current.keys()|job['tool_hashes'].keys()):
        raise ValueError('Active tool/runtime provenance changed; run a fresh matched forecast')
    f=importlib.import_module('forecast_plan');source=Path(job['candidate_path'])
    if source.name.lower()=='automotive-plan.json':raise ValueError('A baseline-only job cannot commission itself; save and compare a scratch proposal')
    proposal=(folder/'candidate.json').read_bytes()
    if source.read_bytes()!=proposal:raise ValueError('Source candidate changed; run a fresh forecast')
    result=json.loads((folder/'result.json').read_text())
    if sha((folder/'result.json').read_bytes())!=job['result_sha256']:raise ValueError('Completed forecast artifact changed')
    snapshot=json.loads((folder/'snapshot.json').read_text())
    live=f.get_snapshot(None)
    f.require_live_parity(live);f.require_live_parity(snapshot)
    if live['time']-snapshot['time']>job['seconds']:
        raise ValueError('Live simulation advanced beyond the saved forecast horizon; run --new-forecast before applying')
    decision=f.conditional_submit(source,proposal,snapshot,(folder/'baseline.json').read_bytes(),result['matched_verdict'],ceiling)
    job['applied_decision']=decision;write(folder/'job.json',job)
    return {**summary(job),'applied_decision':decision}


def run(folder):
    folder=Path(folder).resolve();job=json.loads((folder/'job.json').read_text());start=time.monotonic();last_update=0;last_plant_check=0
    job.pop('launch_unknown',None)
    job.update(status='running',process={'pid':os.getpid(),'start_identity':identity(os.getpid())},heartbeat_at=time.time())
    write(folder/'job.json',job)
    try:
        authorized(job.get('reset_generation'));verify_inputs(folder,job)
        f=importlib.import_module('forecast_plan')
        candidate=f.validate_plan(json.loads((folder/'candidate.json').read_text(encoding='utf-8-sig')))
        baseline=f.validate_plan(json.loads((folder/'baseline.json').read_text(encoding='utf-8-sig')))
        snapshot=json.loads((folder/'snapshot.json').read_text())
        f.require_live_parity(snapshot)
        if f.digest(baseline)!=snapshot['layout']:raise ValueError('Frozen accepted baseline identity mismatch')
        def progress(phase,elapsed):
            nonlocal last_update,last_plant_check
            now=time.monotonic()
            if now-start>MAX_WALL_SECONDS:raise TimeoutError('Forecast exceeded bounded 1800-second CPU job lifetime')
            if now-last_update>=2 or elapsed==job['seconds']:
                authorized(job.get('reset_generation'))
                if now-last_plant_check>=10:
                    try:live=f.get_snapshot(None)
                    except Exception as exc:raise Held('Live pause status unavailable; forecast stopped safely') from exc
                    if live.get('paused') is not False:raise Held('Factory Pause Work is active; no result applied')
                    try:f.require_live_parity(live)
                    except ValueError as exc:raise Held('Host simulator changed; this job is historical and cannot be applied') from exc
                    last_plant_check=now
                job.update(heartbeat_at=time.time(),progress={'phase':phase,'simulated_seconds':elapsed,'total_seconds':job['seconds'],
                           'candidate_simulated_seconds':elapsed if phase=='candidate' else job['seconds'],
                           'baseline_simulated_seconds':elapsed if phase=='baseline' else 0,'wall_seconds':round(now-start,2)})
                write(folder/'job.json',job);last_update=now
        result=f.replay(candidate,baseline,snapshot,job['seconds'],progress=lambda elapsed:progress('candidate',elapsed))
        other=f.replay(baseline,baseline,snapshot,job['seconds'],progress=lambda elapsed:progress('baseline',elapsed))
        f.add_comparison(result,other,job['seconds'],snapshot['time'])
        result.update(candidate_file=job['candidate_file'],candidate_sha256=job['candidate_sha256'],forecast_job_id=job['job_id'])
        authorized(job.get('reset_generation'));verify_inputs(folder,job)
        raw=json.dumps(result,separators=(',',':'),allow_nan=False).encode();write(folder/'result.json',raw)
        artifact=WORK/('forecast-job-'+job['job_id']+'.forecast.json');write(artifact,raw)
        # Publish under the original name only while its bytes still match. The
        # immutable job artifact remains evidence even if the worker edited it.
        source=Path(job['candidate_path'])
        if source.exists() and sha(source.read_bytes())==job['candidate_sha256']:write(source.with_suffix('.forecast.json'),raw)
        job.update(status='complete',result_sha256=sha(raw),result_file=str(artifact),heartbeat_at=time.time(),completed_at=time.time())
        write(folder/'job.json',job)
    except Exception as exc:
        job.update(status='held' if isinstance(exc,Held) else 'failed',error=str(exc)[:1200],heartbeat_at=time.time())
        write(folder/'job.json',job)


if __name__=='__main__':
    if len(sys.argv)!=3 or sys.argv[1]!='--run-job':raise SystemExit('Internal bounded forecast runner')
    run(sys.argv[2])
