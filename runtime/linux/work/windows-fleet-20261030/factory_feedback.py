"""Deliver one due factory observation through the existing serialized model request.
No new agent turns, tasks, factory plans or operator-control changes are created.
"""
import json,time
from pathlib import Path
ROOT=Path('__DGX_LINUX_HOME__/work/automotive-factory')

def prepare(worker,data,control,now=None,root=ROOT):
    if worker!='windows-01' or not control.get('enabled') or control.get('human_control'):return None
    now=time.time() if now is None else now
    try:
        loop=json.loads((root/'improvement-loop-state.json').read_text())
        pending=loop.get('pending')
        if loop.get('paused') or not pending or now-loop['observed_at']>20:return None
        if pending['adjustment']!=loop['adjustment']:return None
        try:receipt=json.loads((root/'improvement-loop-receipt.json').read_text())
        except (OSError,ValueError):receipt={}
        if receipt.get('id')==pending['id']:return None
        text=('FACTORY IMPROVEMENT FEEDBACK '+pending['id']+'\n'
              'Two real minutes have elapsed since your last submitted adjustment or previous feedback. '
              'Continue the existing factory task; do not start another supervisor or reset the simulation. '
              'Evaluate actual customer shipments/hour, queues, material readiness, staffing and cash since your last change. '
              'Inspect the current rendered factory and choose your own next experiment. '
              'Compare against the current baseline, quote and validate, then install an affordable improvement only when justified. '
              'Storage alone is not production throughput. Verify actual final-test and shipping receipts after installation. '
              'If you hold, record evidence and a measurable reconsideration trigger; keep evaluating at subsequent feedback. '
              'Preserve in-progress experiments and operator holds. This is feedback, not a prescribed layout.\n'
              'Measured observation: '+json.dumps(pending['observation'],separators=(',',':')))
        data.setdefault('messages',[]).append({'role':'user','content':text})
        return {'id':pending['id'],'queued_at':pending['queued_at'],'at':now,'adjustment':pending['adjustment'],'delivery':'existing-model-request'}
    except (OSError,ValueError,KeyError,TypeError):return None

def acknowledge(receipt,root=ROOT):
    if receipt:
        p=root/'improvement-loop-receipt.json';tmp=p.with_suffix('.tmp');tmp.write_text(json.dumps(receipt));tmp.replace(p)
