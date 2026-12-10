from pathlib import Path
import subprocess,json,concurrent.futures
r=Path('__DGX_LINUX_HOME__/work/ubuntu-vms-20261028');p=Path('__DGX_LINUX_HOME__/work/vm-workloads-20261028');opts=['-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','UserKnownHostsFile='+str(r/'known_hosts'),'-i',str(r/'vm_ed25519')]
def one(vm):
 c=json.loads((vm/'config.json').read_text());port=str(c['ssh_port']);target='__DGX_GUEST_USER_AT____DGX_LOOPBACK__'
 subprocess.run(['scp','-q',*opts,'-P',port,str(p/'source/finalize_guest.py'),target+':/tmp/finalize_guest.py'],check=True)
 z=subprocess.run(['ssh',*opts,'-p',port,target,'python3 /tmp/finalize_guest.py'],text=True,capture_output=True,check=True);print(c['id'],z.stdout.strip())
with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:list(pool.map(one,sorted(r.glob('vm-0[1-6]'))))
