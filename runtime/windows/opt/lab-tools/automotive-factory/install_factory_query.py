"""Add the Windows-01 factory briefing to its existing owned launch, preserving original query."""
import json
from pathlib import Path

root=Path('C:/Swarm')
state=root/'state'
worker=json.loads((state/'worker.json').read_text(encoding='utf-8-sig'))
ctl=json.loads((state/'control.json').read_text(encoding='utf-8-sig'))
if worker.get('id')!='windows-01' or not ctl.get('enabled') or ctl.get('human_control'):
    raise SystemExit('Factory is held or identity differs')
src=Path(__file__).parent
for name in ('factory_steer.py','factory_turn_coach.py','decision_memory.py'):
    payload=(src/name).read_bytes()
    compile(payload,name,'exec')
    temp=(root/name).with_suffix('.query-next')
    temp.write_bytes(payload)
    temp.replace(root/name)
runner=root/'agent_runner.py'
s=runner.read_text(encoding='utf-8')
marker='    child=subprocess.Popen([a.exe,*args],'
attach='    from factory_turn_coach import prepare_query\n    args=prepare_query(args)\n'
if 'from factory_turn_coach import prepare_query' not in s:
    if s.count(marker)!=1:
        raise ValueError('Unknown query launch boundary')
    s=s.replace(marker,attach+marker)
    compile(s,str(runner),'exec')
    temp=runner.with_suffix('.factory-query-next')
    temp.write_text(s,encoding='utf-8')
    if not runner.with_suffix(".before-factory-query.py").exists():
        runner.with_suffix(".before-factory-query.py").write_bytes(runner.read_bytes())
    temp.replace(runner)

# Keep the older operator research brief as a reference. The live operator task
# and the company's current ledger are the authority for this running workshop.
import os
import stat
work=root/'work'/'windows-01'
inputs=work/'inputs'
reference=inputs/'reference'/'heat-pump-commission'
reference.mkdir(parents=True,exist_ok=True)
brief="""# Automotive production operations

Operate the existing Car, Truck and Van company. Start with the current operator assignment in /home/worker/factory-state/factory-commission.txt and the live dispatch figures at http://__DGX_LOOPBACK__:8765/api/factory-live. These take precedence over earlier design studies and handoff notes.

Each turn review the previous capacity decision, spendable cash, material waits and measured customer deliveries per simulated hour versus the rate required for accepted orders' 21-day deadlines. Diagnose the binding resource. Choose an affordable capacity, labor, purchasing or routing decision, run a matched replay of the live floor and candidate against the same shift, and inspect customer dispatches and any new bottleneck. Publish justified changes to the operating plan, verify the real charge and actual customer shipments, then make the next operating decision. Preserve the active factory, order book and inspection gates.

The historical heat-pump program is available in inputs/reference/heat-pump-commission. Its facility assumptions, rendering milestones and delivery targets belonged to an earlier project.
"""
def publish(path,text):
    data=text.encode('utf-8')
    if path.exists() and path.read_bytes()==data:return
    mode=stat.S_IMODE(path.stat().st_mode) if path.exists() else None
    if mode is not None and not mode&stat.S_IWRITE:path.chmod(mode|stat.S_IWRITE)
    try:
        temp=path.with_suffix(path.suffix+'.factory-next')
        temp.write_bytes(data)
        temp.replace(path)
    finally:
        if mode is not None and path.exists():path.chmod(mode)
for name in ('project.json','FACTORY-COMMISSION.md','research-plan.json'):
    path=inputs/name
    if path.is_file() and not (reference/name).exists():
        (reference/name).write_bytes(path.read_bytes())
publish(inputs/'project.json',json.dumps(dict(workload='Automotive factory operations',name='Automotive works',title='Operate the automotive production line',
    project='automotive-factory',revision='20261110-production-operations',brief=brief,input_role='Current operator task',
    brief_file='inputs/FACTORY-COMMISSION.md',previous_commission='inputs/reference/heat-pump-commission'),indent=2))
publish(inputs/'FACTORY-COMMISSION.md',brief)
publish(inputs/'research-plan.json',json.dumps({'revision':'20261110-production-operations','assignment':'Use the current automotive commissioning brief. Author the next operating experiment from observed delivery performance and bottlenecks.','brief_file':'inputs/FACTORY-COMMISSION.md'},indent=2))
outdated='Read inputs/project.json and inputs/FACTORY-COMMISSION.md. This supersedes the legacy job-shop-only task. Keep useful baseline evidence but now design and evaluate the physical heat-pump factory. No authored spatial layout is currently published.'
for name in ('AGENTS.md','prompt.txt'):
    path=work/name
    if path.is_file():
        original=path.read_text(encoding='utf-8-sig')
        if outdated in original:
            publish(path,original.replace(outdated,'Use the active automotive operations task in inputs/FACTORY-COMMISSION.md and the current turn assignment in /home/worker/factory-state/factory-commission.txt.'))

# Check the same reader called on future supervisor launches, without launching a turn.
import sys,time
sys.path.insert(0,str(root))
import factory_steer
now=time.time()
report=factory_steer.current_pace(now)
evidence={'sample_time':now,'pace':report}
try:
    import urllib.request
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open('http://__DGX_LOOPBACK__:8765/api/factory-live',timeout=5) as response:
        floor=json.load(response)
    evidence.update(age=time.time()-floor.get('desktop_snapshot_at',0),sim_second=floor.get('time'),
                    has_pace=bool(floor.get('vehicleSales',{}).get('dispatch_pace')),paused=floor.get('paused'),
                    has_spendable='available_to_spend' in floor.get('factoryFinance',{}))
except (ValueError,OSError) as error:
    evidence['issue']=type(error).__name__
(state/'factory-turn-input-check.json').write_text(json.dumps(evidence),encoding='utf-8')
