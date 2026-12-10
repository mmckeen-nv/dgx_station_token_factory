from pathlib import Path
import subprocess,json,concurrent.futures,time,fcntl
r=Path('__DGX_LINUX_HOME__/work/ubuntu-vms-20261028');p=Path('__DGX_LINUX_HOME__/work/vm-workloads-20261028');opts=['-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','UserKnownHostsFile='+str(r/'known_hosts'),'-i',str(r/'vm_ed25519')]
lock=(p/'computer-use-reload.lock').open('w');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
probe='''from pathlib import Path
import json,os,subprocess
p=Path.home()/'workloads';s=json.loads((p/'status.json').read_text());s={'running':s.get('running'),'turn':s.get('turn'),'pid':s.get('pid')};s['hold']=(p/'STOP').exists() and (p/'STOP').read_text()=='computer-use-router-rollout-20261029'
try:os.kill(s['pid'],0);s['child_alive']=True
except (ProcessLookupError,TypeError):s['child_alive']=False
print(json.dumps(s))
'''
def one(vm):
 c=json.loads((vm/'config.json').read_text());target='__DGX_GUEST_USER_AT____DGX_LOOPBACK__';port=str(c['ssh_port']);deadline=time.time()+1800;receipt=p/('computer-use-reloaded-'+c['id']+'.json')
 while time.time()<deadline:
  z=subprocess.run(['ssh',*opts,'-p',port,target,'python3 -'],input=probe,text=True,capture_output=True,timeout=20);s=json.loads(z.stdout)
  if not s['hold']:raise RuntimeError(c['id']+' rollout hold not owned')
  if not s['running'] and not s['child_alive']:
   subprocess.run(['ssh',*opts,'-p',port,target,'sudo -n systemctl restart hermes-workload.service'],check=True,timeout=20)
   s.update(at=time.time(),reloaded=True,held=True);receipt.write_text(json.dumps(s,indent=2));print(c['id'],json.dumps(s),flush=True);return s
  time.sleep(10)
 receipt.write_text(json.dumps({'pending':'current turn remains active','at':time.time()}));return None
with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:rows=list(pool.map(one,sorted(r.glob('vm-0[1-6]'))))
print('ALL_IDLE' if all(rows) else 'PENDING',flush=True)
