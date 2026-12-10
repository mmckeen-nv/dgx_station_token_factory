from pathlib import Path
import subprocess,json,concurrent.futures
r=Path('__DGX_LINUX_HOME__/work/ubuntu-vms-20261028');p=Path('__DGX_LINUX_HOME__/work/vm-workloads-20261028');opts=['-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','UserKnownHostsFile='+str(r/'known_hosts'),'-i',str(r/'vm_ed25519')]
cmd='env DISPLAY=:1 XAUTHORITY=__DGX_GUEST_HOME__/.Xauthority DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus HTTP_PROXY=http://__DGX_LOOPBACK__:19080 HTTPS_PROXY=http://__DGX_LOOPBACK__:19080 NO_PROXY=localhost,__DGX_LOOPBACK__ HERMES_HOME=__DGX_GUEST_HOME__/.hermes-vm PATH=__DGX_GUEST_HOME__/.local/bin:__DGX_GUEST_HOME__/workload-env/bin:/usr/bin:/bin PYTHONPATH=__DGX_GUEST_HOME__/hermes-agent __DGX_GUEST_HOME__/workload-env/bin/python /tmp/verify.py'
def one(vm):
 c=json.loads((vm/'config.json').read_text());port=str(c['ssh_port']);target='__DGX_GUEST_USER_AT____DGX_LOOPBACK__'
 for n in ['diagnostic_app.py','verify.py']:subprocess.run(['scp','-q',*opts,'-P',port,str(p/'source'/n),target+':/tmp/'+n],check=True)
 z=subprocess.run(['ssh',*opts,'-p',port,target,cmd],text=True,capture_output=True,timeout=90);lines=z.stdout.strip().splitlines();data=json.loads(lines[-1]) if lines else {'error':z.stderr[-200:]};print(c['id'],json.dumps(data));return c['id'],data
with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:data=dict(pool.map(one,sorted(r.glob('vm-0[1-6]'))))
(p/'computer-use-verification.json').write_text(json.dumps(data,indent=2))
