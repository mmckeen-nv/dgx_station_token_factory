"""Bridge Windows-01 operator controls to Hermes's native steering queue."""
import os
import hashlib
import json
import time
from pathlib import Path

STATE = Path('/home/worker/factory-state')
MATERIALS = Path('C:/Swarm/work/windows-01/deliverables/job-000000/factory-shift/materials')

def steer_commission(agent, assignment, now):
    """Deliver a changed operator brief at one native boundary without replaying telemetry."""
    static, marker, _ = assignment.partition('\n\nCURRENT AUTOMOTIVE HOST VALIDATION:')
    static = static.strip()
    if not static or not marker:
        return
    digest = hashlib.sha256(static.encode()).hexdigest()
    path = STATE/'factory-commission-receipt.json'
    try:
        previous = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        previous = {}
    if previous.get('sha256') == digest or now - previous.get('queued_at', 0) < 20:
        return
    full = STATE/'factory-commission.txt'
    try:
        old = set(full.read_text(encoding='utf-8').split('\n\n'))
    except OSError:
        old = set()
    paragraphs = static.split('\n\n')
    changed = [p for p in paragraphs[1:] if p not in old]
    selected = [paragraphs[0], *changed]
    tmp = full.with_suffix('.next.txt')
    tmp.write_text(static, encoding='utf-8')
    tmp.replace(full)
    message = ('Updated factory commissioning instructions. Full operator brief in '
               '/home/worker/factory-state/factory-commission.txt.\n'+'\n\n'.join(selected)[:4300])
    if agent.steer(message):
        tmp = path.with_suffix('.next')
        tmp.write_text(json.dumps({'sha256':digest, 'queued_at':now}), encoding='utf-8')
        tmp.replace(path)

def steer_factory(agent):
    try:
        control = json.loads((STATE/'control.json').read_text(encoding='utf-8-sig'))
        if not getattr(agent, '_factory_steer_observed', False):
            (STATE/'factory-steer-boundary.json').write_text(json.dumps({
                'pid':os.getpid(), 'runtime':str(Path(__file__).parent), 'at':time.time(),
                'enabled':bool(control.get('enabled')), 'human_control':bool(control.get('human_control'))
            }),encoding='utf-8')
            agent._factory_steer_observed=True
        if not control.get('enabled') or control.get('human_control') or time.time()-control['updated_at']>60:
            return
        brief, separator, assignment = control['feedback'].partition('\n\n[BACKGROUND FACTORY ASSIGNMENT]')
        if not brief.startswith('LIVE FACTORY CONTROL'):
            return
        data = json.loads(brief.split('Current plant: ',1)[1])
        revision = data['revision']
        if separator:
            steer_commission(agent, assignment, time.time())
        if getattr(agent,'_factory_operator_revision',None)==revision:
            return
        decision_file = MATERIALS/'live-decision.json'
        if decision_file.exists():
            try:
                decision=json.loads(decision_file.read_text(encoding='utf-8-sig'))
                if decision.get('control_revision')==revision and decision.get('reason') and decision.get('operatingUnits')==data.get('operatingUnits'):
                    return
            except ValueError:
                pass
        if agent.steer(brief):
            agent._factory_operator_revision=revision
            receipt={'control_revision':revision,'queued_at':time.time()}
            (MATERIALS/'live-steering-receipt.json').write_text(json.dumps(receipt))
    except (OSError, ValueError, KeyError, TypeError, IndexError):
        return
