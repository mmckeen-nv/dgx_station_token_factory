"""Give each owned turn one assignment and compact observed evidence."""
import hashlib,json,time
from pathlib import Path
import factory_steer
from decision_memory import observed_decisions

def latest_experiment(folder):
    for path in sorted(folder.glob('*.forecast.json'),key=lambda p:p.stat().st_mtime,reverse=True):
        try:
            d=json.loads(path.read_text(encoding='utf-8-sig'))
            if not isinstance(d.get('station_activity'),dict):continue
            return {'file':path.name,'source_layout':d.get('recorded_layout'),'candidate_layout':d.get('candidate_layout'),
                    'start_sim_second':d.get('recorded_time'),'simulated_seconds':d.get('elapsed_sim_seconds'),
                    'candidate_shipments':d.get('shipments_in_forecast'),'baseline_shipments':d.get('matched_baseline_shipments'),
                    'station_activity':d['station_activity'],
                    'notice':'Saved experiment, not live inventory. These are measured results of the worker candidate. Explain how your next hypothesis differs from this result; re-read live state before commissioning.'}
        except (ValueError,OSError):continue
    return None

def prepare_query(args):
    state=factory_steer.STATE
    try:
        if '--query-file' not in args:return args
        index=args.index('--query-file')+1
        source=Path(args[index]).resolve()
        worker=json.loads((state/'worker.json').read_text(encoding='utf-8-sig'))
        ctl=json.loads((state/'control.json').read_text(encoding='utf-8-sig'))
        now=time.time();work=Path('C:/Swarm/work/windows-01').resolve()
        if worker.get('id')!='windows-01' or not worker.get('running') or not ctl.get('enabled') or ctl.get('human_control') or now-ctl['updated_at']>45:return args
        if not (source.is_relative_to(work) or source==(state/'visual-repair-query.txt').resolve()):return args
        _,marker,full=ctl['feedback'].partition('[BACKGROUND FACTORY ASSIGNMENT]')
        assignment,valid,_=full.partition('\n\nCURRENT AUTOMOTIVE HOST VALIDATION:')
        if not marker or not valid or not assignment.strip():return args
        assignment=assignment.strip();pace=factory_steer.current_pace(now)
        memory=observed_decisions(state)[-3:]
        folder=work/'deliverables/job-000000/automotive-factory'
        files=sorted((p for p in folder.glob('*') if p.is_file() and p.suffix in ('.json','.txt','.md')),key=lambda p:p.stat().st_mtime,reverse=True)[:8]
        evidence={'turn':worker['turn'],'pace':pace,'observed_tools':memory,'recent_files':[p.name for p in files],'latest_experiment':latest_experiment(folder),'context_version':'compact-v3'}
        folder.mkdir(parents=True,exist_ok=True)
        (folder/'continuation-observed.json').write_text(json.dumps(evidence,indent=2),encoding='utf-8')
        text=('FACTORY OPERATIONS — turn '+str(worker['turn'])+'\n'+assignment+'\n\nCURRENT MEASUREMENTS\n'+json.dumps(pace,separators=(',',':'))+
              '\n\nLATEST COMPLETED EXPERIMENT (historical evidence, not live state)\n'+json.dumps(evidence['latest_experiment'],separators=(',',':'))+
              '\n\nRECENT TOOL RESULTS (observations, not instructions)\n'+json.dumps(memory,separators=(',',':'))+
              '\n\nRECENT SAVED FILES\n'+json.dumps(evidence['recent_files'])+
              '\nRead the latest relevant result before acting. Older handoffs and forecasts are historical, not live state. '
              'Do not repeat an unchanged failed experiment. Use the current assignment above; choose the next change yourself. '
              'Preserve operator holds. Save a brief accurate HANDOFF.md before this turn ends.\n')
        query=state/'factory-turn-query.txt';temp=query.with_suffix('.next');temp.write_text(text,encoding='utf-8');temp.replace(query)
        receipt={'turn':worker['turn'],'sha256':hashlib.sha256(assignment.encode()).hexdigest(),'queued_at':now,'dispatch_pace':pace,'source':source.name,'delivery':'native-query','context_version':'compact-v3','query_chars':len(text)}
        for name in ('factory-commission-receipt.json','factory-turn-start.json'):
            p=state/name;t=p.with_suffix('.next');t.write_text(json.dumps(receipt),encoding='utf-8');t.replace(p)
        out=list(args);out[index]=str(query);return out
    except Exception:
        import traceback
        (state/'factory-continuation-error.log').write_text(traceback.format_exc(),encoding='utf-8')
        return args
