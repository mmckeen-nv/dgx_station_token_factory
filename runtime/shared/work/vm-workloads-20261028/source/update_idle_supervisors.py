from pathlib import Path
import subprocess,json,time,concurrent.futures,fcntl
p=Path('__DGX_LINUX_HOME__/work/vm-workloads-20261028');r=Path('__DGX_LINUX_HOME__/work/ubuntu-vms-20261028');lock=(p/'supervisor-update.lock').open('w');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
def update(vm):
 c=json.loads((vm/'config.json').read_text());opts=['-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','UserKnownHostsFile='+str(r/'known_hosts'),'-i',str(r/'vm_ed25519')];target='__DGX_GUEST_USER_AT____DGX_LOOPBACK__';port=str(c['ssh_port']);deadline=time.time()+1200
 def ssh(cmd):return subprocess.run(['ssh',*opts,'-p',port,target,cmd],capture_output=True,text=True,timeout=20)
 while time.time()<deadline:
  z=ssh('cat ~/workloads/status.json')
  try:status=json.loads(z.stdout)
  except ValueError:time.sleep(5);continue
  if not status.get('running'):
   # Child has exited and its inference request has settled. Stop the idle supervisor only.
   ssh('sudo systemctl stop hermes-workload.service')
   subprocess.run(['scp',*opts,'-P',port,str(p/'source/run_agent.py'),target+':__DGX_GUEST_HOME__/workloads/run_agent.py'],check=True)
   z=ssh('sudo systemctl start hermes-workload.service');assert z.returncode==0
   (p/('supervisor-updated-'+c['id']+'.json')).write_text(json.dumps({'id':c['id'],'after_turn':status['turn'],'at':time.time(),'prior_child_settled':True}));return
  time.sleep(5)
 (p/('supervisor-updated-'+c['id']+'.json')).write_text(json.dumps({'id':c['id'],'pending':'active turn preserved'}))
with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:list(pool.map(update,sorted(r.glob('vm-0[1-6]'))))
