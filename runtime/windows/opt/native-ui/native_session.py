"""Open the installed harness UI in its existing worker namespace, on demand."""
import base64
import json
import os
import secrets
import signal
import socket
import sqlite3
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import quote

WORK = Path('__DGX_STATE_ROOT__/workers')
STATE = Path('/run/tokenfactory-native')
roster = json.loads((WORK.parent/'roster.json').read_text())
workers = {w['id']: (24201+i, w['runtime']) for i, w in enumerate(roster)
           if not (WORK/w['id']/'state/windows-guest-owner').exists()}
NODE = '__DGX_OPT_ROOT__/harnesses/node_modules/.bin/'

def sandbox(ident):
    workspace = (WORK/ident/'workspace').stat()
    for fd in Path('/proc').glob('[0-9]*/fd/1'):
        try:
            log = os.readlink(fd)
            if log != str(WORK/ident/'logs/namespace.log'):
                continue
            proc = fd.parent.parent
            root = (proc/'root/workspace').stat()
            if (root.st_dev,root.st_ino)!=(workspace.st_dev,workspace.st_ino):
                continue
            if any(os.readlink(proc/'ns'/ns)==os.readlink('/proc/self/ns/'+ns)
                   for ns in ('mnt','net','user','pid')):
                continue
            if (proc/'comm').read_text().strip()=='sleep':
                return proc
        except (OSError,ValueError):
            continue
    raise RuntimeError('This worker has no active sandbox.')

def active_session(ident, runtime):
    root=WORK/ident
    h=root/'home'
    st=json.loads(Path('__DGX_SERVICE_ROOT__/state/workers.json').read_text()).get(ident,{})
    if st.get('status')!='working':
        raise RuntimeError('The supervisor is between native turns.')
    started=float(st['started_at'])
    turn_log=str(root/'logs'/('turn-%06d.jsonl'%st['turn']))
    if runtime=='openclaw':
        state=json.loads((h/'.openclaw/agents/main/sessions/sessions.json').read_text())
        # Match the session UUID on the currently running agent process, rather
        # than selecting a stale session after the scheduled work advances.
        for fd in Path('/proc').glob('[0-9]*/fd/1'):
            try:
                if os.readlink(fd)!=turn_log:
                    continue
                argv=(fd.parent.parent/'cmdline').read_bytes().decode().split('\0')
                if '--session-id' in argv:
                    key='agent:main:explicit:'+argv[argv.index('--session-id')+1]
                    if key in state:return key
            except (OSError,ValueError,IndexError,UnicodeError):
                continue
        raise RuntimeError('The current OpenClaw turn has not registered its native session yet.')
    if runtime=='opencode':
        from native_archive import turn_session
        return turn_session(root,st)
    path=h/('.hermes/state.db' if runtime=='hermes' else '.local/share/opencode/opencode.db')
    sql=("SELECT id FROM sessions WHERE source='oneshot' AND started_at >= ? AND ended_at IS NULL ORDER BY started_at DESC LIMIT 1" if runtime=='hermes'
         else 'SELECT id FROM session WHERE directory=? AND time_created >= ? ORDER BY time_created DESC LIMIT 1')
    with sqlite3.connect('file:'+str(path)+'?mode=ro',uri=True,timeout=1) as db:
        row=db.execute(sql,(started-1,) if runtime=='hermes' else ('/workspace',int((started-1)*1000))).fetchone()
        if not row:raise RuntimeError('The current harness turn has not registered its native session yet.')
        return row[0]

def connected(path):
    try:
        with socket.socket(socket.AF_UNIX) as sock:
            sock.settimeout(.5)
            sock.connect(str(path));sock.sendall(b'GET / HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n')
            return sock.recv(12).startswith(b'HTTP/')
    except OSError:
        return False

def stop_locked(ident):
    pids=STATE/(ident+'.pids')
    if pids.exists():
        for pid,stamp in json.loads(pids.read_text()):
            try:
                if Path(f'/proc/{pid}/stat').read_text().split()[21]==stamp:
                    os.killpg(pid,signal.SIGTERM)
            except (FileNotFoundError,ProcessLookupError):pass
        pids.unlink(missing_ok=True)
    for suffix in ['.sock','.namespace']:
        (STATE/(ident+suffix)).unlink(missing_ok=True)


def stop(ident):
    import fcntl
    if ident not in workers or not STATE.exists():
        return
    with (STATE/(ident+'.lock')).open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        stop_locked(ident)


def start(ident, runtime, port, session):
    import fcntl
    work=WORK/ident
    if Path('__DGX_SERVICE_ROOT__/state/PAUSE').exists():
        raise RuntimeError('The operator paused this worker.')
    proc=sandbox(ident)
    namespace=os.readlink(proc/'ns/net')
    STATE.mkdir(mode=0o700,exist_ok=True)
    sock=STATE/(ident+'.sock')
    with (STATE/(ident+'.lock')).open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        marker=STATE/(ident+'.namespace')
        # OpenCode's native terminal resumes this exact session. Restart the UI
        # relay when the supervisor moves to another session.
        desired=namespace+(' scoped3 '+session if runtime=='opencode' else '')+(' native-tui-v1' if runtime=='hermes' else '')
        if not (marker.is_file() and marker.read_text()==desired and connected(sock)):
            stop_locked(ident)
            pids=STATE/(ident+'.pids')
            base=['nsenter','--target',proc.name,'--user','--mount','--uts','--ipc','--net','--pid','--root','--wdns=/workspace',
                  '--setuid','1000','--setgid','1000','/usr/bin/env','-i','HOME=/home/worker','LANG=C.UTF-8','TERM=xterm-256color','PATH=/usr/bin:/bin',
                  'WORKER_USE_EXISTING_PROXY=1','/bin/bash','__DGX_OPT_ROOT__/worker_entry.sh','env','OPENCODE_CONFIG=/home/worker/opencode.json',
                  'OPENCODE_DISABLE_PROJECT_CONFIG=1','OPENCLAW_STATE_DIR=/home/worker/.openclaw']
            if runtime=='hermes':
                if not Path('__DGX_OPT_ROOT__/hermes/hermes_cli/web_dist/index.html').exists():raise RuntimeError('Building the installed Hermes dashboard frontend.')
                app=['HERMES_NODE=__DGX_OPT_ROOT__/node-v24.11.1-linux-arm64/bin/node','__DGX_OPT_ROOT__/hermes/.venv/bin/hermes','dashboard','--skip-build','--isolated','--no-open','--host','__DGX_LOOPBACK__','--port',str(port)]
            elif runtime=='opencode':
                # Permit overlapping dashboard tabs on the same scoped session.
                # Each namespace has independent loopback listeners. The private
                # server reads the actual worker database and executes native UI
                # requests. Its scoped adapter limits the official TUI picker.
                import shutil
                dest=work/'state/opencode_scope.cjs'
                shutil.copyfile(Path(__file__).with_name('opencode_scope.cjs'),dest)
                dest.chmod(0o644)
                api_port,scope_port=port+150,port+300
                app=['/usr/bin/ttyd','-i','lo','-p',str(port),'-O','-W','-m','3',NODE+'opencode','attach',
                     f'http://__DGX_LOOPBACK__:{scope_port}','--session',session,'--dir','/workspace']

            else:
                # Place the separate UI config in the read-only worker-control
                # bind. Keep the worker's own gateway config and state intact.
                c=work/'state/ui-gateway.json'
                token_path=STATE/(ident+'.token')
                if not token_path.exists():
                    token_path.write_text(secrets.token_urlsafe(32));token_path.chmod(0o600)
                token=token_path.read_text()
                cfg=json.loads((work/'home/openclaw.json').read_text())
                cfg['gateway']={'mode':'local','bind':'loopback','port':port,'auth':{'mode':'token','token':token},
                    'controlUi':{'allowedOrigins':[f'http://__DGX_LOOPBACK__:{port}',f'http://localhost:{port}']}}
                cfg['cron']={'enabled':False};cfg.setdefault('agents',{}).setdefault('defaults',{}).setdefault('heartbeat',{})['every']='0m'
                c.write_text(json.dumps(cfg));c.chmod(0o640);os.chown(c,0,1000)
                app=['OPENCLAW_CONFIG_PATH=/run/worker-control/ui-gateway.json','OPENCLAW_SKIP_CHANNELS=1',NODE+'openclaw','gateway','run','--bind','loopback','--port',str(port)]
            with (STATE/(ident+'.log')).open('ab') as log:
                # The root listener lives only on an operator socket. socat
                # shares the worker netns but never obtains shell input.
                relay=subprocess.Popen(['nsenter','--net='+str(proc/'ns/net'),'socat',
                    'UNIX-LISTEN:'+str(sock)+',fork,mode=0600','TCP:__DGX_LOOPBACK__:'+str(port)],
                    stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
                launched=[relay]
                if runtime=='opencode':
                    for command in ([NODE+'opencode','serve','--hostname','__DGX_LOOPBACK__','--port',str(api_port)],
                                    ['__DGX_OPT_ROOT__/node-v24.11.1-linux-arm64/bin/node','/run/worker-control/opencode_scope.cjs',str(scope_port),str(api_port),session]):
                        launched.append(subprocess.Popen(base+command,stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True))
                ui=subprocess.Popen(base+app,stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True)
                launched.append(ui)
                pids.write_text(json.dumps([[p.pid,Path(f'/proc/{p.pid}/stat').read_text().split()[21]] for p in launched]))
                marker.write_text(desired)
                deadline=time.monotonic()+40
                while time.monotonic()<deadline:
                    if ui.poll() is not None:raise RuntimeError('Native UI startup exited. Check the worker UI service log.')
                    if connected(sock):break
                    time.sleep(.35)
                else:raise RuntimeError('Native UI startup timed out.')
    if runtime=='openclaw':
        return '/chat?session='+quote(session,safe='')+'#token='+quote((STATE/(ident+'.token')).read_text(),safe='')
    if runtime=='hermes':return '/chat?resume='+quote(session,safe='')
    return '/'

if __name__=='__main__':
    if sys.argv[1]=='list':print(json.dumps(workers))
    elif sys.argv[1]=='archive':
        from native_archive import archive_workers
        print(json.dumps(archive_workers(workers,WORK)))
    elif sys.argv[1]=='stop':stop(sys.argv[2])
    else:
        ident=sys.argv[1]
        try:
            port,runtime=workers[ident]
            session=active_session(ident,runtime)
            print(json.dumps({'path':start(ident,runtime,port,session),'session':session}))
        except Exception as exc:
            print(json.dumps({'error':str(exc)[:160]}));sys.exit(1)
