from pathlib import Path
import subprocess,json,concurrent.futures
r=Path('__DGX_LINUX_HOME__/work/ubuntu-vms-20261028');p=Path('__DGX_LINUX_HOME__/work/vm-workloads-20261028');opts=['-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','UserKnownHostsFile='+str(r/'known_hosts'),'-i',str(r/'vm_ed25519')]
script='''from pathlib import Path
import json,subprocess,time
h=Path.home();p=h/"workloads";s=json.loads((p/"status.json").read_text());pid=s.get("pid");f=Path("/proc")/str(pid)/"cmdline";args=f.read_bytes().decode().split("\\0") if f.exists() else []
try:i=args.index("--toolsets");toolsets=args[i+1]
except ValueError:toolsets=None
r={"at":time.time(),"turn":s.get("turn"),"running":s.get("running") and bool(args),"toolsets":toolsets,"stop_exists":(p/"STOP").exists(),"smoke":json.loads((p/"computer-use-verification.json").read_text()),"robotics_stale_override_removed": "ROBOTICS ACTION DUE NOW" not in (p/"run_agent.py").read_text() if "Robotics" in json.loads((p/"role.json").read_text())["name"] else None};print(json.dumps(r))
'''
def one(vm):
 c=json.loads((vm/'config.json').read_text());z=subprocess.run(['ssh',*opts,'-p',str(c['ssh_port']),'__DGX_GUEST_USER_AT____DGX_LOOPBACK__','python3 -'],input=script,text=True,capture_output=True,check=True,timeout=20);return c['id'],json.loads(z.stdout)
with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:rows=dict(pool.map(one,sorted(r.glob('vm-0[1-6]'))))
(p/'computer-use-final.json').write_text(json.dumps(rows,indent=2));print(json.dumps(rows))
