from pathlib import Path
import subprocess,json,concurrent.futures,hashlib
r=Path('__DGX_LINUX_HOME__/work/ubuntu-vms-20261028');p=Path('__DGX_LINUX_HOME__/work/vm-workloads-20261028');archive=p/'cua-driver-20261029.tar.gz'
assert hashlib.sha256(archive.read_bytes()).hexdigest()=='2c49efc4fc9a44a9246c7ef84ef8f1fff53f065cf6217dfd5c2e69175dc594a4'
opts=['-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','UserKnownHostsFile='+str(r/'known_hosts'),'-i',str(r/'vm_ed25519')]
def install(vm):
 c=json.loads((vm/'config.json').read_text());port=str(c['ssh_port']);target='__DGX_GUEST_USER_AT____DGX_LOOPBACK__'
 for src in [archive,p/'source/install_computer_guest.py']:
  subprocess.run(['scp','-q',*opts,'-P',port,str(src),target+':/tmp/'+src.name],check=True)
 result=subprocess.run(['ssh',*opts,'-p',port,target,'python3 /tmp/install_computer_guest.py'],capture_output=True,text=True,timeout=300)
 print(c['id'],result.returncode,result.stdout[-1500:],result.stderr[-800:]);return result.returncode
with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:codes=list(pool.map(install,sorted(r.glob('vm-0[1-6]'))))
raise SystemExit(max(codes))
