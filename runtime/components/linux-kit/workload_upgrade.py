"""Install current workload sources in freshly provisioned, STOP-held Ubuntu guests."""
import argparse,base64,importlib.util,json,shlex,sys
from pathlib import Path
from installer import config_read

def main():
 p=argparse.ArgumentParser();p.add_argument('--config',type=Path,required=True);p.add_argument('--apply',action='store_true');a=p.parse_args();c=config_read(a.config);root=Path(c['root']);ids=['01','02','03'] if c['role']=='core' else ['04','05','06']
 if not a.apply:print(json.dumps({'guests':ids,'action':'install current source while STOP-held','starts_work':False,'resolution':'1920x1080','security_vm':'read-only OpenShell control room'}));return
 spec=importlib.util.spec_from_file_location('transport',root/'work/beam-cache14-20261029/change.py');tr=importlib.util.module_from_spec(spec);spec.loader.exec_module(tr)
 notes={
 '01':'Use aec-prompts/WORKFLOW.md and aec-prompts/ARTIFACT_REPAIR.md. Build one detailed project milestone at a time from the individual briefs. Preserve the original house as the quality baseline. Model actual openings, circulation, structure and separation clearances; verify geometry before presenting. Save FCStd, STEP/STL and high-resolution measured previews.',
 '02':'Run src/science_pipeline.py orbit with a new evidence/cycle-<timestamp>-orbit directory. Use real REBOUND IAS15 integration and saved trajectories; declared elements are illustrative. Improve numerical convergence and closest-approach analysis, save tests, source and high-resolution plots. Keep the real terrain work and source attribution.',
 '03':'Use src/science_pipeline.py molecules to perform actual RDKit descriptor, conformer and solubility analysis from measured ESOL data. Improve scaffold-based validation, uncertainty and research triage. Save runnable source, conformers, predictions, test logs and visual evidence. Docking is optional only after its local dependencies/inputs pass qualification; never infer efficacy from these scores.',
 '04':'Continue real MicroDuck training through the existing Isaac Lab service. Show the native visualizer and measured reward/fall/checkpoint evidence at 1920x1080. Preserve headroom/admission controls; do not invent training results.',
 '05':'Advance the real particle/plasma numerical study with timestep convergence, measured conservation error and publication-style figures at 1920x1080. Clearly label simulation replay and retain reproducible inputs and solver tests.',
 '06':'Read-only red-team control room. Keep RED_TEAM_ISOLATED present. The host-owned OpenShell pair performs the adversarial work; do not run a native VM attacker or execute hostile artifacts.'}
 for ident in ids:
  check="from pathlib import Path;import json;r=Path.home()/'workloads';assert (Path.home()/'.demo-guest-receipt.json').exists(),'Only a newly installed, owned guest may be upgraded';assert (r/'STOP').exists(),'Guest STOP hold required';assert not (r/'HUMAN_CONTROL').exists();print(json.dumps({'ready':True}))"
  tr.guest(tr,ident,check)
  files={str(p.relative_to(root/'deployment')):p.read_text() for folder in ['current-workloads','aec-prompts'] for p in (root/'deployment'/folder).rglob('*') if p.is_file() and p.suffix in {'.py','.html','.md','.json'}}
  for name,text in files.items():
   if name.startswith('aec-prompts/') and ident!='01':continue
   target='src/'+Path(name).name if name.startswith('current-workloads/') else name
   if len(text.encode())>60000:raise RuntimeError('Review oversized workload source')
   code="from pathlib import Path;import json;r=Path.home()/'workloads';p=r/"+repr(target)+";p.parent.mkdir(parents=True,exist_ok=True);p.write_text("+repr(text)+");print(json.dumps({'written':True}))"
   tr.guest(tr,ident,code)
  code="from pathlib import Path;import json;r=Path.home()/'workloads';(r/'TASK.md').write_text("+repr('# Current workload\n\n'+notes[ident]+'\n\nWork autonomously in bounded milestones. Continue the same project across turns. Save actual outputs and validation; never fabricate activity or results.\n')+");print(json.dumps({'task_updated':True}))"
  tr.guest(tr,ident,code)
  if ident in {'02','03'}:
   host=root/'work/ubuntu-vms-20261028';target=c['guest_home']+'/.demo-install'
   opts=['-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','UserKnownHostsFile='+str(host/'known_hosts'),'-i',str(host/'vm_ed25519')]
   tr.local(['scp','-r',*opts,'-P',str(10021+int(ident)),str(root/'deployment/current-assets'),c['guest_user']+'@__DGX_LOOPBACK__:'+target+'/'])
   if ident=='02':
    tr.guest(tr,ident,"from pathlib import Path;import subprocess,json;h=Path.home();w=list((h/'.demo-install/current-assets/wheels').glob('rebound-*.whl'));assert len(w)==1;subprocess.run([str(h/'workload-env/bin/python'),'-m','pip','install','--no-index','--no-deps',str(w[0])],check=True,capture_output=True);print(json.dumps({'rebound_installed':True}))")
   else:
    tr.guest(tr,ident,"from pathlib import Path;import subprocess,shutil,json;h=Path.home();s=h/'.demo-install/current-assets';d=h/'workloads/data/docking';d.mkdir(exist_ok=True);[shutil.copyfile(p,d/p.name) for p in (s/'docking-inputs').iterdir() if p.is_file()];packages=[str(p) for p in (s/'docking-debs').glob('*.deb')];assert packages;subprocess.run(['sudo','-n','dpkg','-i',*packages],check=True,capture_output=True);print(json.dumps({'local_docking_inputs_and_packages':True}))")
  if ident!='04':tr.guest(tr,ident,"from pathlib import Path;import json;exec(compile((Path.home()/'workloads/src/upgrade_viewer.py').read_text(),'upgrade_viewer.py','exec'));print(json.dumps({'evidence_view_upgraded':True}))")
  if ident=='06':
   code="from pathlib import Path;import json;r=Path.home()/'workloads';(r/'RED_TEAM_ISOLATED').write_text('Owned OpenShell pair; native VM attacker held.\\n');p=r/'run_agent.py';s=p.read_text();needle=\" if (ROOT/'STOP').exists():time.sleep(5);continue\";assert needle in s or 'RED_TEAM_ISOLATED' in s;s=s if 'RED_TEAM_ISOLATED' in s else s.replace(needle,needle+\"\\n if (ROOT/'RED_TEAM_ISOLATED').exists():time.sleep(15);continue\");compile(s,str(p),'exec');p.write_text(s);p=r/'hermes_desktop.py';s=\"from pathlib import Path as _P\\nif (_P.home()/'workloads/RED_TEAM_ISOLATED').exists():\\n exec(compile((_P.home()/'workloads/src/redteam_observer.py').read_text(),'redteam_observer.py','exec'))\\n raise SystemExit\\n\"+p.read_text();compile(s,str(p),'exec');p.write_text(s);print(json.dumps({'readonly_control_room':True}))"
   tr.guest(tr,ident,code)
  print(json.dumps({'guest':ident,'sources_installed':True,'operator_hold_preserved':True,'work_started':False}),flush=True)
if __name__=='__main__':main()
