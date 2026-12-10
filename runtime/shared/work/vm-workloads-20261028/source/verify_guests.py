from pathlib import Path
import subprocess,json,time
p=Path('__DGX_LINUX_HOME__/work/vm-workloads-20261028');r=Path('__DGX_LINUX_HOME__/work/ubuntu-vms-20261028');rows=[]
script='''from pathlib import Path
import json,subprocess,os
r=Path.home()/'workloads';d=json.loads((r/'status.json').read_text());services={s:subprocess.run(['systemctl','is-active',s],capture_output=True,text=True).stdout.strip() for s in ['hermes-workload.service','hermes-evidence.service','hermes-heartbeat.service']};files=[f for f in (r/'evidence').rglob('*') if f.is_file()];d.update(services=services,evidence_files=len(files),source_files=[str(f.relative_to(r)) for f in (r/'src').rglob('*.py')],evidence_paths=[str(f.relative_to(r)) for f in files][:40]);print(json.dumps(d))'''
for vm in sorted(r.glob('vm-0[1-6]')):
 c=json.loads((vm/'config.json').read_text());args=['ssh','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','UserKnownHostsFile='+str(r/'known_hosts'),'-i',str(r/'vm_ed25519'),'-p',str(c['ssh_port']),'__DGX_GUEST_USER_AT____DGX_LOOPBACK__','python3 -'];result=subprocess.run(args,input=script,text=True,capture_output=True,timeout=15)
 try:d=json.loads(result.stdout);d['id']=c['id'];rows.append(d)
 except ValueError:rows.append({'id':c['id'],'error':'Guest verification unavailable'})
report={'at':time.time(),'workers':rows};(p/'guest-verification.json').write_text(json.dumps(report,indent=2));print(json.dumps([{'id':x['id'],'name':x.get('name'),'services':x.get('services'),'turn':x.get('turn'),'session':x.get('session'),'evidence_files':x.get('evidence_files')} for x in rows],indent=2))
