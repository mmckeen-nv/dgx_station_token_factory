"""Install the two Windows-01 runtime adapters into its one pinned Hermes workspace."""
import hashlib
import json
import os
import shutil
import stat
from pathlib import Path

home = Path(os.environ['LOCALAPPDATA'])/'hermes'
control_dir = Path('/home/worker/factory-state')
instance=json.loads((control_dir/'instance.json').read_text(encoding='utf-8-sig'))
if instance['id'] != 'windows-01':
    raise SystemExit('Factory adapter requires Windows-01')
control=json.loads((control_dir/'control.json').read_text(encoding='utf-8-sig'))
if not control.get('enabled') or control.get('human_control'):
    raise SystemExit('Factory held')
roots=list((home/'installs').glob('*/environments/*/workspace/agent/agent_runtime_helpers.py'))
if len(roots)!=1:
    raise SystemExit('Expected exactly one installed worker runtime')
src=Path(__file__).parent
for dest in (home/'hermes-agent'/'agent', roots[0].parent):
    updates={}
    for name,marker,replacement in (
        ('agent_runtime_helpers.py','    steer_text = agent._drain_pending_steer()',
         '    from agent.factory_steer import steer_factory\n    steer_factory(agent)\n    steer_text = agent._drain_pending_steer()'),
        ('turn_iteration_prep.py','    _pre_api_steer = agent._drain_pending_steer()',
         '    from agent.factory_steer import steer_factory\n    steer_factory(agent)\n    _pre_api_steer = agent._drain_pending_steer()'),
        ('turn_api_request.py','    sanitize_outbound_kwargs(agent, api_kwargs)',
         '    sanitize_outbound_kwargs(agent, api_kwargs)\n    from agent.factory_request_view import project as project_factory_request\n    project_factory_request(api_kwargs, approx_tokens)')):
        target=dest/name
        text=target.read_text(encoding='utf-8')
        if replacement in text:continue
        if text.count(marker)!=1:raise ValueError('Missing runtime boundary: '+name)
        updated=text.replace(marker,replacement)
        compile(updated,str(target),'exec')
        updates[target]=updated
    for name in ('factory_steer.py','factory_request_view.py'):
        source=src/name
        compile(source.read_bytes(),str(source),'exec')
        file=dest/name
        if file.is_file():file.chmod(stat.S_IREAD | stat.S_IWRITE)
        shutil.copyfile(source,file)
    for target,updated in updates.items():
        backup=target.with_suffix('.before-factory')
        if not backup.exists():shutil.copyfile(target,backup)
        tmp=target.with_suffix('.next');tmp.write_text(updated,encoding='utf-8');tmp.replace(target)
receipt={p:hashlib.sha256((dest/p).read_bytes()).hexdigest() for p in ('agent_runtime_helpers.py','turn_api_request.py','factory_steer.py','factory_request_view.py')}
(control_dir/'factory-pinned-runtime-receipt.json').write_text(json.dumps(receipt))
