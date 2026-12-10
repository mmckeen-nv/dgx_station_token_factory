from pathlib import Path
import subprocess,json,concurrent.futures,time,fcntl
p=Path('__DGX_LINUX_HOME__/work/vm-workloads-20261028');r=Path('__DGX_LINUX_HOME__/work/ubuntu-vms-20261028')
lock=(p/'bootstrap.lock').open('w');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
def command(vm):
 c=json.loads((vm/'config.json').read_text());id=c['id'];base=['-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','UserKnownHostsFile='+str(r/'known_hosts'),'-i',str(r/'vm_ed25519')];port=str(c['ssh_port']);log=(p/('bootstrap-'+id+'.log')).open('a')
 def run(args):subprocess.run(args,stdout=log,stderr=subprocess.STDOUT,check=True)
 marker=p/('bootstrap-'+id+'.json')
 if marker.exists() and json.loads(marker.read_text()).get('complete'):return
 try:
  run(['ssh',*base,'-p',port,'__DGX_GUEST_USER_AT____DGX_LOOPBACK__','mkdir -p ~/hermes-agent ~/workloads ~/workload-evidence'])
  run(['scp',*base,'-P',port,str(p/'hermes-agent.tar.gz'),str(p/'source/bootstrap.sh'),'__DGX_GUEST_USER_AT____DGX_LOOPBACK__:__DGX_GUEST_HOME__/'])
  run(['ssh',*base,'-o','ExitOnForwardFailure=yes','-R','__DGX_LOOPBACK__:19080:__DGX_LOOPBACK__:19080','-p',port,'__DGX_GUEST_USER_AT____DGX_LOOPBACK__','tar -xzf ~/hermes-agent.tar.gz -C ~/hermes-agent && bash ~/bootstrap.sh'])
  marker.write_text(json.dumps({'id':id,'complete':True,'at':time.time()}))
 except subprocess.CalledProcessError as e:marker.write_text(json.dumps({'id':id,'complete':False,'error':'bootstrap exit '+str(e.returncode),'at':time.time()}))
with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:list(pool.map(command,sorted(r.glob('vm-0[1-6]'))))
