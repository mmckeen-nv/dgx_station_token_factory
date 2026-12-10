from pathlib import Path
import subprocess,json,concurrent.futures,time
r=Path('__DGX_LINUX_HOME__/work/ubuntu-vms-20261028');p=Path('__DGX_LINUX_HOME__/work/vm-workloads-20261028');opts=['-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','UserKnownHostsFile='+str(r/'known_hosts'),'-i',str(r/'vm_ed25519')]
script='''from pathlib import Path
import json,time,urllib.request,subprocess,os
h=Path.home();root=h/"workloads";v=json.loads((root/"computer-use-verification.json").read_text());assert v["ok"] and time.time()-v["at"]<180
c=json.loads((h/".hermes-vm/config.yaml").read_text());req=urllib.request.Request("http://__DGX_LOOPBACK__:19002/api/control-status",headers={"Authorization":"Bearer "+c["model"]["api_key"]})
with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req,timeout=3) as f:control=json.load(f)
assert control.get("known") is True and control.get("human_control") is False
hold=root/"STOP";assert hold.read_text()=="computer-use-router-rollout-20261029";assert subprocess.check_output(["systemctl","is-active","hermes-workload.service"],text=True).strip()=="active";hold.unlink()
print(json.dumps({"released":True,"computer_use_verified":True,"human_control_clear":True,"at":time.time()}))
'''
def one(vm):
 c=json.loads((vm/'config.json').read_text());z=subprocess.run(['ssh',*opts,'-p',str(c['ssh_port']),'__DGX_GUEST_USER_AT____DGX_LOOPBACK__','python3 -'],input=script,text=True,capture_output=True,check=True,timeout=20);print(c['id'],z.stdout.strip());return c['id'],json.loads(z.stdout)
with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:rows=dict(pool.map(one,sorted(r.glob('vm-0[1-6]'))))
(p/'computer-use-resumed.json').write_text(json.dumps(rows,indent=2))
