"""One-time Windows-01 handoff from the previous turn to a newly loaded local Hermes gateway."""
import json
import os
import time
import urllib.request
from pathlib import Path
from gateway.status import get_running_pid
from hermes_cli import gateway_windows as windows

state=Path('/home/worker/factory-state')
pending=state/'factory-runtime-reload.pending'
receipt=state/'factory-runtime-reload.json'
runner=Path('C:/Swarm/agent_runner.py')
start_line='    # BEGIN windows-01 one-time local runtime handoff\n'
end_line='    # END windows-01 one-time local runtime handoff\n'

def log(phase,**fields):
    tmp=receipt.with_suffix('.next');tmp.write_text(json.dumps(dict(at=time.time(),phase=phase,**fields)));tmp.replace(receipt)
def authorized():
    info=json.loads((state/'control.json').read_text(encoding='utf-8-sig'))
    return bool(info.get('enabled') and not info.get('human_control') and time.time()-info.get('updated_at',0)<45)
def unhook():
    current=runner.read_text(encoding='utf-8-sig')
    if start_line in current:
        before,_,rest=current.partition(start_line)
        _,sep,after=rest.partition(end_line)
        if not sep:raise ValueError('Incomplete one-time wrapper')
        updated=before+after;compile(updated,str(runner),'exec')
        tmp=runner.with_suffix('.handoff-next');tmp.write_text(updated,encoding='utf-8');tmp.replace(runner)
    pending.unlink(missing_ok=True)
def main():
    cfg=json.loads((state/'instance.json').read_text(encoding='utf-8-sig'))
    if cfg['id']!='windows-01' or not pending.is_file() or not authorized():return
    old=int(pending.read_text(encoding='utf-8-sig').strip())
    # The sole turn runner calls here only after its previous process exited and before spawning the next.
    # The host gateway independently confirms that detached/racing inference is also clear.
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for _ in range(15):
        if not authorized():return
        with opener.open(cfg['endpoint'].rstrip('/')+'/api/workers',timeout=3) as response:
            row=next(x for x in json.load(response)['workers'] if x['id']=='windows-01')
        if row['active_requests']==row['queued_requests']==0:break
        time.sleep(1)
    else:log('wait_next_idle_turn');return
    current=get_running_pid()
    if current==old:
        log('draining_at_confirmed_idle_boundary',old_pid=old,active=0,queued=0)
        if not windows._drain_gateway_pid(old,40):
            log('graceful_stop_timed_out',old_pid=old);return
    if not get_running_pid():
        os.environ['HERMES_GATEWAY_INSTALL_START_ON_LOGIN']='0'
        windows.start()
    if not windows._wait_for_gateway_ready(timeout_s=20):
        log('replacement_starting',old_pid=old);return
    new=get_running_pid()
    if new and new!=old:
        log('reloaded',old_pid=old,new_pid=new,active_before=0,queued_before=0)
        unhook()
if __name__=='__main__':
    try:main()
    except Exception as exc:log('error',error=type(exc).__name__+': '+str(exc)[:160])
