import json,os,shutil,stat
from pathlib import Path
state=Path('/home/worker/factory-state');runner=Path('C:/Swarm/agent_runner.py')
cfg=json.loads((state/'instance.json').read_text(encoding='utf-8-sig'));assert cfg['id']=='windows-01'
ctl=json.loads((state/'control.json').read_text(encoding='utf-8-sig'));assert ctl['enabled'] and not ctl['human_control']
home=Path(os.environ['LOCALAPPDATA'])/'hermes';expected=8676
pid=json.loads((home/'gateway.pid').read_text(encoding='utf-8-sig'))
actual=int(pid['pid'] if isinstance(pid,dict) else pid);assert actual==expected, 'Original gateway is already gone'
destdirs=[home/'hermes-agent'/'agent']+[p for p in (home/'installs').glob('*/environments/*/workspace/agent') if p.is_dir()]
src=Path(__file__).with_name('factory_gateway_handoff.py')
for d in destdirs:shutil.copyfile(src,d/src.name)
text=runner.read_text(encoding='utf-8-sig')
marker="    child=subprocess.Popen([a.exe,*args]"
s='''    # BEGIN windows-01 one-time local runtime handoff
    if os.name=='nt' and Path('/home/worker/factory-state/factory-runtime-reload.pending').is_file():
        subprocess.run([a.exe,'--run-module','agent.factory_gateway_handoff'],stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,env=env)
        after=json.loads(Path('/home/worker/factory-state/control.json').read_text(encoding='utf-8-sig'))
        if not after.get('enabled') or after.get('human_control'):return 0
    # END windows-01 one-time local runtime handoff
'''
assert text.count(marker)==1
if s not in text:
    new=text.replace(marker,s+marker);compile(new,str(runner),'exec')
    tmp=runner.with_suffix('.handoff-next');tmp.write_text(new,encoding='utf-8')
    runner.chmod(stat.S_IREAD|stat.S_IWRITE);tmp.replace(runner)
(state/'factory-runtime-reload.pending').write_text(str(actual))
