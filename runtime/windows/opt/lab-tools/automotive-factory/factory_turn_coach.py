"""Give each owned turn one assignment and compact observed evidence."""
import errno,hashlib,json,time,subprocess,sys,re,math
from pathlib import Path
import factory_steer
from decision_memory import observed_decisions, forecast_sessions, durable_forecast_jobs, recent_tool_failures, sanitized, redact
from flow_metrics import customer_flow

TOOLS=Path('C:/Swarm/tools/automotive-validator')
STATE_READ_RETRY_SECONDS=0.75
STATE_READ_RETRY_INTERVAL=0.05


def read_turn_state(state):
    """Retry only transient file collisions, reopening fresh control on each try."""
    deadline=time.monotonic()+STATE_READ_RETRY_SECONDS
    while True:
        try:
            ctl=json.loads((state/'control.json').read_text(encoding='utf-8-sig'))
            if (not isinstance(ctl,dict) or not ctl.get('enabled') or ctl.get('human_control')
                    or type(ctl.get('updated_at')) not in (int,float)
                    or not math.isfinite(ctl['updated_at']) or time.time()-ctl['updated_at']>45):return None
            worker=json.loads((state/'worker.json').read_text(encoding='utf-8-sig'))
            if (not isinstance(worker,dict) or worker.get('id')!='windows-01'
                    or not worker.get('running') or type(worker.get('turn')) is not int):return None
            return worker,ctl
        except (OSError,json.JSONDecodeError,UnicodeDecodeError) as exc:
            transient=(isinstance(exc,(PermissionError,FileNotFoundError,json.JSONDecodeError,UnicodeDecodeError))
                       or getattr(exc,'errno',None) in (errno.EACCES,errno.EPERM,errno.ENOENT,errno.EBUSY)
                       or getattr(exc,'winerror',None) in (5,32,33))
            remaining=deadline-time.monotonic()
            if not transient or remaining<=0:raise
            time.sleep(min(STATE_READ_RETRY_INTERVAL,remaining))


def recent_paths(folder,pattern,limit):
    rows=[]
    for path in folder.glob(pattern):
        try:
            stat=path.stat()
            if path.is_file():rows.append((stat.st_mtime,path))
        except OSError:continue
    return [path for _,path in sorted(rows,key=lambda row:row[0],reverse=True)[:limit]]


def active_simulation():
    """Read the exact currently selected tool release without importing its code."""
    try:
        version=(TOOLS/'enterprise-current.txt').read_text().strip()
        if not version or Path(version).name!=version:return None
        release=TOOLS/'enterprise-tools'/version
        sources={name:hashlib.sha256((release/name).read_bytes()).hexdigest()
                 for name in ('engine.py','production_schedule.py')}
        return {'release':version,'path':release,'sources':sources}
    except OSError:return None

def candidate_identity(path, active):
    """Use the active validator's exact normalization, in a bounded isolated read."""
    try:
        raw=path.read_bytes();result={'file':path.name,'sha256':hashlib.sha256(raw).hexdigest()}
        code=("import sys,json;from pathlib import Path;sys.path.insert(0,sys.argv[1]);"
              "from engine import validate_plan,digest;"
              "print(json.dumps({'layout':digest(validate_plan(json.loads(sys.stdin.read())))}))")
        checked=subprocess.run([sys.executable,'-c',code,str(active['path'])],input=raw.decode('utf-8-sig'),
                               capture_output=True,text=True,timeout=10,check=True)
        result.update(json.loads(checked.stdout));return result
    except (OSError,ValueError,subprocess.SubprocessError) as exc:
        return {'file':path.name,'unverified':type(exc).__name__}

def latest_experiment(folder, live_layout=None, active=None):
    active=active_simulation() if active is None else active
    historical = None;identity_checks=0
    for path in recent_paths(folder,'*.forecast.json',32):
        try:
            if path.stat().st_size>8*1024*1024:continue
            d=json.loads(path.read_text(encoding='utf-8-sig'))
            if not isinstance(d,dict) or not isinstance(d.get('station_activity'),dict):continue
            result = {'file':path.name,'source_layout':d.get('recorded_layout'),'candidate_layout':d.get('candidate_layout'),
                    'start_sim_second':d.get('recorded_time'),'simulated_seconds':d.get('elapsed_sim_seconds'),
                    'candidate_shipments':d.get('shipments_in_forecast'),'baseline_shipments':d.get('matched_baseline_shipments'),
                    'station_activity':d['station_activity'],
                    'notice':'Saved experiment, not live inventory. These are measured results of the worker candidate. Explain how your next hypothesis differs from this result; re-read live state before commissioning.'}
            matched=d.get('matched_verdict',{})
            traces=matched.get('customer_departures',{}) if isinstance(matched,dict) else {}
            if not isinstance(traces,dict):traces={}
            result['customer_flow']={}
            for name,departures in (('candidate',d.get('customer_departures',traces.get('candidate'))),('baseline',traces.get('baseline'))):
                if isinstance(departures,list):
                    try:result['customer_flow'][name]=customer_flow(departures,d.get('elapsed_sim_seconds'))
                    except (ValueError,TypeError):result['customer_flow'][name]={'unverified':'Invalid or incomplete recorded departure trace'}
            sources=d.get('simulation_sources',{})
            if not isinstance(sources,dict):sources={}
            result['simulation_sources']=sources
            result['active_simulation_sources']=active['sources'] if active else None
            result['matches_live_layout']=bool(live_layout and d.get('recorded_layout')==live_layout)
            result['matches_active_simulation']=bool(active and sources and all(sources.get(k)==v for k,v in active['sources'].items()))
            candidate_name=d.get('candidate_file',path.name.replace('.forecast.json','.json'))
            safe_name=isinstance(candidate_name,str) and candidate_name not in ('.','..') and not any(c in candidate_name for c in ('/','\\'))
            candidate=folder/candidate_name if safe_name else folder/'invalid-candidate-name'
            identity={'file':candidate.name,'unverified':'Prior floor/simulator or active release unavailable'}
            if safe_name and result['matches_live_layout'] and result['matches_active_simulation']:
                if identity_checks<4:
                    identity=candidate_identity(candidate,active);identity_checks+=1
                else:identity={'file':candidate.name,'unverified':'Bounded context check limit; inspect this artifact directly'}
            result['saved_candidate_identity']=identity
            result['matches_saved_candidate']=bool(identity.get('layout') and identity['layout']==d.get('candidate_layout'))
            if d.get('candidate_sha256'):
                result['matches_saved_candidate']=result['matches_saved_candidate'] and identity.get('sha256')==d['candidate_sha256']
            reasons=[]
            if not result['matches_live_layout']:reasons.append('source floor differs from live layout or is unknown')
            if not result['matches_active_simulation']:reasons.append('simulation module hashes differ from the active release or are unverified')
            if not result['matches_saved_candidate']:reasons.append('saved candidate was overwritten, is missing, or its current identity could not be verified')
            result['current_evidence']=not reasons
            if not reasons:
                return result
            result['notice']='HISTORICAL EXPERIMENT ONLY: '+ '; '.join(reasons)+'. Its recorded results remain evidence of that prior run, not proof about the current candidate or simulator. Do not commission from this evidence.'
            if historical is None:
                historical = result
        except (ValueError,OSError,TypeError,AttributeError,KeyError):continue
    return historical

def saved_handoff(folder):
    """Carry the worker's own unfinished reasoning across budgeted fresh turns."""
    path = folder/'HANDOFF.md'
    try:
        text = path.read_text(encoding='utf-8-sig');modified_at=path.stat().st_mtime
    except (OSError,UnicodeError):
        return None
    text=redact(text);limit = 12000
    turn=re.search(r'(?im)^\s*#*\s*handoff\s+turn\s+(\d+)\b',text)
    return {'file':path.name,'modified_at':modified_at,
            'recorded_turn':int(turn.group(1)) if turn else None,
            'text':text if len(text)<=limit else text[:9000]+'\n[Handoff excerpt; read the saved file for omitted middle.]\n'+text[-3000:],
            'notice':'Worker-authored continuation, not live state. Continue its unfinished experiment when relevant; reconcile any recorded layout and measurements with the live floor.'}

def saved_progress(folder):
    """Retain the worker's latest explicit decision, without inventing one."""
    path=folder/'progress.json'
    try:
        if path.stat().st_size>64000:return None
        data=json.loads(path.read_text(encoding='utf-8-sig'))
        if not isinstance(data,dict):return None
        keys=('turn','step','layout','previous_layout','candidate','candidate_change','job_id',
              'forecast_result','quoted_capital_usd','decision','live_verified','shipped','status','next')
        return {'file':path.name,'modified_at':path.stat().st_mtime,
                'recorded_turn':data.get('turn') if type(data.get('turn')) is int else None,
                'data':sanitized({k:data[k] for k in keys if k in data}),
                'notice':'Worker-authored progress, not proof of live acceptance. Reconcile with current measurements and verified job receipts.'}
    except (OSError,ValueError):return None

def continuation_handoff(folder,progress):
    handoff=saved_handoff(folder)
    if (handoff and progress and type(handoff.get('recorded_turn')) is int
            and type(progress.get('recorded_turn')) is int
            and handoff['recorded_turn']<progress['recorded_turn']
            and handoff['modified_at']<=progress['modified_at']):
        handoff={k:v for k,v in handoff.items() if k!='text'}
        handoff.update(superseded=True,
            notice='Older worker handoff; newer progress.json is included above. The original file is preserved for historical reasoning, but its old commands/status are not repeated as the current assignment. Reconcile current progress with verified receipts.')
    return handoff

def experiment_history(folder,live_layout,active):
    """Carry a bounded measured ledger, not just the last experiment in a cycle."""
    rows=[];seen=set();sources=active.get('sources') if active else None
    for path in recent_paths(folder,'*.forecast.json',32):
        try:
            if path.stat().st_size>8*1024*1024:continue
            d=json.loads(path.read_text(encoding='utf-8-sig'))
            if not isinstance(d,dict) or not isinstance(d.get('station_activity'),dict):continue
            identity=d.get('forecast_job_id') or (d.get('candidate_sha256'),d.get('recorded_time'),d.get('candidate_layout'))
            if identity in seen:continue
            seen.add(identity)
            verdict=d.get('matched_verdict',{})
            if not isinstance(verdict,dict):verdict={}
            row={k:d[k] for k in ('forecast_job_id','candidate_file','candidate_sha256','recorded_layout',
                'recorded_time','candidate_layout','elapsed_sim_seconds') if k in d}
            row.update(file=path.name,baseline_customer_units=verdict.get('baseline_customer_units'),
                candidate_customer_units=verdict.get('candidate_customer_units',d.get('customer_shipments')),
                matches_live_layout=bool(live_layout and d.get('recorded_layout')==live_layout),
                matches_active_simulation=bool(sources and d.get('simulation_sources')==sources))
            flow=verdict.get('flow_improvement',{})
            if isinstance(flow,dict):row['flow_verdict']={k:flow[k] for k in ('improved','criterion') if k in flow}
            rows.append(sanitized(row))
            if len(rows)==8:break
        except (OSError,ValueError,TypeError):continue
    return {'experiments':rows,'notice':'Measured prior experiments, not current permissions or a proposed design. Repeating the same candidate requires explaining the materially changed starting conditions or hypothesis. Different start times alone do not demonstrate a useful change. Re-read live state and use guarded matched evaluation before commissioning.'}

def prepare_query(args):
    state=factory_steer.STATE
    try:
        if '--query-file' not in args:return args
        index=args.index('--query-file')+1
        source=Path(args[index]).resolve()
        owned=read_turn_state(state)
        if owned is None:return args
        worker,ctl=owned
        now=time.time();work=Path('C:/Swarm/work/windows-01').resolve()
        if not (source.is_relative_to(work) or source==(state/'visual-repair-query.txt').resolve()):return args
        _,marker,full=ctl['feedback'].partition('[BACKGROUND FACTORY ASSIGNMENT]')
        assignment,valid,_=full.partition('\n\nCURRENT AUTOMOTIVE HOST VALIDATION:')
        if not marker or not valid or not assignment.strip():return args
        assignment=assignment.strip();pace=factory_steer.current_pace(now)
        if pace:
            pace={**pace,'deadline_required_customer_per_hour':pace.get('required_customer_per_hour'),
                  'operating_target_customer_per_hour':4,
                  'pace_notice':'The deadline minimum covers current order obligations; the operator production target is 4 customer vehicles/hour. Deadline on_pace does not establish that production target.'}
        memory=observed_decisions(state)[-3:]
        failures=recent_tool_failures(state)
        sessions=forecast_sessions(state)
        jobs=durable_forecast_jobs(state)
        folder=work/'deliverables/job-000000/automotive-factory'
        progress=saved_progress(folder)
        history=experiment_history(folder,(pace or {}).get('layout'),active_simulation())
        files=[p for p in recent_paths(folder,'*',32) if p.suffix in ('.json','.txt','.md')][:8]
        evidence={'turn':worker['turn'],'pace':pace,'observed_tools':memory,'recent_tool_failures':failures,'recent_files':[p.name for p in files],
                  'latest_experiment':latest_experiment(folder,(pace or {}).get('layout')),
                  'worker_progress':progress,'worker_handoff':continuation_handoff(folder,progress),'experiment_history':history,'background_forecast_sessions':sessions,'durable_forecast_jobs':jobs,'context_version':'compact-v6'}
        folder.mkdir(parents=True,exist_ok=True)
        (folder/'continuation-observed.json').write_text(json.dumps(evidence,indent=2),encoding='utf-8')
        text=('FACTORY OPERATIONS — turn '+str(worker['turn'])+'\n'+assignment+'\n\nCURRENT MEASUREMENTS\n'+json.dumps(pace,separators=(',',':'))+
              '\n\nYOUR LATEST SAVED PROGRESS (reconcile with live measurements and job receipts)\n'+json.dumps(progress,separators=(',',':'))+
              '\n\nYOUR SAVED HANDOFF (historical if superseded by newer progress)\n'+json.dumps(evidence['worker_handoff'],separators=(',',':'))+
              '\n\nRECENT EXPERIMENT LEDGER (recorded outcomes, not live state)\n'+json.dumps(history,separators=(',',':'))+
              '\n\nLATEST COMPLETED EXPERIMENT (historical evidence, not live state)\n'+json.dumps(evidence['latest_experiment'],separators=(',',':'))+
              '\n\nRECENT TOOL RESULTS (observations, not instructions)\n'+json.dumps(memory,separators=(',',':'))+
              '\n\nRECENT DISTINCT TOOL FAILURES (historical observations; reconcile before retry)\n'+json.dumps(failures,separators=(',',':'))+
              '\n\nBACKGROUND FORECAST SESSION EVIDENCE (not a claim of current liveness)\n'+json.dumps(sessions,separators=(',',':'))+
              '\n\nDURABLE FORECAST JOB EVIDENCE (observed status; inspect before starting another)\n'+json.dumps(jobs,separators=(',',':'))+
              '\n\nRECENT SAVED FILES\n'+json.dumps(evidence['recent_files'])+
              '\nRead the latest relevant result before acting. Older handoffs and forecasts are historical, not live state. '
              'Before launching another long forecast, inspect preserved session evidence and use the native process tool to check a relevant existing session. A launch record does not establish completion; verify the saved forecast horizon and simulation hashes. '
              'Do not repeat an unchanged failed experiment. Use the current assignment above; choose the next change yourself. '
              'Preserve operator holds. Save a brief accurate HANDOFF.md before this turn ends.\n')
        query=state/'factory-turn-query.txt';temp=query.with_suffix('.next');temp.write_text(text,encoding='utf-8');temp.replace(query)
        # The runtime steering adapter trusts the receipt hash below. Publish the
        # corresponding full brief first, or it can leave yesterday's task file
        # in place while believing this assignment is already synchronized.
        commission=state/'factory-commission.txt';temp=commission.with_suffix('.next')
        temp.write_text(assignment,encoding='utf-8');temp.replace(commission)
        receipt={'turn':worker['turn'],'sha256':hashlib.sha256(assignment.encode()).hexdigest(),'queued_at':now,'dispatch_pace':pace,'source':source.name,'delivery':'native-query','context_version':'compact-v6','query_chars':len(text),'handoff_included':bool(evidence['worker_handoff'] and 'text' in evidence['worker_handoff']),'progress_included':progress is not None,'background_forecast_evidence_count':len(sessions)}
        for name in ('factory-commission-receipt.json','factory-turn-start.json'):
            p=state/name;t=p.with_suffix('.next');t.write_text(json.dumps(receipt),encoding='utf-8');t.replace(p)
        out=list(args);out[index]=str(query);return out
    except Exception:
        import traceback
        (state/'factory-continuation-error.log').write_text(traceback.format_exc(),encoding='utf-8')
        return args
