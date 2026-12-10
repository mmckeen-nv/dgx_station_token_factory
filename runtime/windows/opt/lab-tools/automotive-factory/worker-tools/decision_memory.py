"""Bounded native tool evidence. No engineering decisions or manufactured outcomes."""
import hashlib,json,re,time
from pathlib import Path

_PROCESS_ID_FIELDS={'process_id','session_id','processId','sessionId','pid','id'}
_TERMINAL_OPTIONS=('background','notify','notify_on_complete','timeout','persist_on_release','heartbeat')


def _recent_logs(state,limit):
    rows=[]
    for path in Path(state).glob('events-*.jsonl'):
        try:rows.append((path.stat().st_mtime,path))
        except OSError:continue
    return [path for _,path in sorted(rows,key=lambda row:row[0])[-limit:]]


def _event_lines(path):
    # Retention/publication can remove a prior session while context is built.
    # Ignore that optional history instead of losing the current assignment.
    try:
        with path.open('rb') as stream:
            stream.seek(0,2);start=max(0,stream.tell()-8*1024*1024);stream.seek(start)
            if start:stream.readline()
            return stream.read().decode('utf-8',errors='replace').splitlines()
    except OSError:return ()


def sanitized(value,depth=0):
    """Keep bounded native evidence without publishing credentials."""
    if depth>6:return '[Nested evidence omitted]'
    if isinstance(value,dict):
        return {str(k):('[redacted]' if re.search(r'(?i)(password|secret|token|api[_-]?key|authorization)',str(k)) else sanitized(v,depth+1)) for k,v in list(value.items())[:24]}
    if isinstance(value,list):return [sanitized(v,depth+1) for v in value[:8]]
    if isinstance(value,str):
        try:
            decoded,end=json.JSONDecoder().raw_decode(value.lstrip())
            if isinstance(decoded,(dict,list)):
                result=sanitized(decoded,depth+1);suffix=value.lstrip()[end:].strip()
                return {'envelope':result,'trailing_text':sanitized(suffix,depth+1)} if suffix else result
        except ValueError:pass
        text=redact(value)
        return text if len(text)<=3000 else text[:2000]+'\n[Native evidence excerpt]\n'+text[-1000:]
    return value

def _result_identifiers(value,depth=0):
    if depth>6:return set()
    if isinstance(value,str):
        try:value=json.JSONDecoder().raw_decode(value.lstrip())[0]
        except ValueError:return set()
    if not isinstance(value,dict):return set()
    result={str(v) for k,v in value.items() if k in _PROCESS_ID_FIELDS and type(v) in (str,int) and str(v) and len(str(v))<=160}
    for key in ('output','stdout','stderr','result','data'):
        if key in value:result.update(_result_identifiers(value[key],depth+1))
    return result

def _background_result(value,depth=0):
    """Recognize native promotion evidence, never infer it from requested timeout."""
    if depth>6:return False
    if isinstance(value,str):
        try:value=json.JSONDecoder().raw_decode(value.lstrip())[0]
        except ValueError:return False
    if not isinstance(value,dict):return False
    if (value.get('status')=='yielded_to_background' or value.get('promoted_from_foreground')
            or value.get('auto_backgrounded') is True):
        return bool(_result_identifiers(value))
    return any(_background_result(value[key],depth+1) for key in ('output','stdout','stderr','result','data') if key in value)

def forecast_sessions(state):
    """Preserve observed background sessions; do not infer process completion.

    Tool names are deliberately not assumed. A later native call belongs here
    only when its explicit process/session argument matches an ID actually
    returned by an earlier factory forecast launch.
    """
    sessions=[];calls={};by_id={}
    logs=_recent_logs(state,12)
    for log in logs:
        for line in _event_lines(log):
            try:event=json.loads(line).get('event',{})
            except (ValueError,AttributeError):continue
            if not isinstance(event,dict):continue
            cid=event.get('tool_call_id');args=event.get('input',{})
            if event.get('type')=='tool_use' and isinstance(args,dict):
                command=args.get('command','')
                if isinstance(command,str) and re.search(r'forecast\.cmd\b',command,re.I):
                    record={'origin_log':log.name,'command':redact(command)[:600],
                            'launch_options':sanitized({k:args[k] for k in _TERMINAL_OPTIONS if k in args}),
                            'process_ids':[],'polls':[],'completion_verified':False,
                            'notice':'Observed native session only. Verify the saved full forecast, source/candidate identity and completed duration before accepting completion or launching a replacement.'}
                    explicit=args.get('background') is True
                    if explicit:sessions.append(record)
                    calls[cid]=('launch' if explicit else 'possible_launch',record)
                else:
                    ids={str(v) for k,v in args.items() if k in _PROCESS_ID_FIELDS and type(v) in (str,int)}
                    matching=[by_id[i] for i in ids if i in by_id]
                    if matching:
                        record=matching[0]
                        poll={'log':log.name,'tool':event.get('name',event.get('tool_name',event.get('tool'))),'input':sanitized(args)}
                        record['polls'].append(poll);record['polls']=record['polls'][-3:];calls[cid]=('poll',poll)
            elif event.get('type')=='tool_result' and cid in calls:
                kind,record=calls.pop(cid);raw=event.get('output','')
                record['result']=sanitized(raw)
                _,metadata=terminal_evidence(raw);record['terminal_status']=metadata
                if kind in ('launch','possible_launch'):
                    if kind=='possible_launch':
                        if not _background_result(raw):continue
                        record['observed_auto_background']=True
                        sessions.append(record)
                    record['process_ids']=sorted(_result_identifiers(raw))
                    for ident in record['process_ids']:by_id[ident]=record
    return sessions[-3:]

def durable_forecast_jobs(state):
    """Latest observed job status, restricted to jobs a forecast launch returned."""
    jobs={};calls={}
    for log in _recent_logs(state,12):
        for line in _event_lines(log):
            try:event=json.loads(line).get('event',{})
            except (ValueError,AttributeError):continue
            if not isinstance(event,dict):continue
            cid=event.get('tool_call_id');args=event.get('input',{})
            if event.get('type')=='tool_use' and isinstance(args,dict):
                command=args.get('command','')
                if isinstance(command,str) and re.search(r'forecast\.cmd\b',command,re.I):calls[cid]=command
            elif event.get('type')=='tool_result' and cid in calls:
                command=calls.pop(cid)
                try:
                    body,_=terminal_evidence(event.get('output',''));result=decode_result(body)
                except (ValueError,TypeError,AttributeError):continue
                ident=result.get('job_id')
                if result.get('mode')!='forecast_job' or not isinstance(ident,str) or not re.fullmatch(r'[a-fA-F0-9]{8,64}',ident):continue
                is_poll=bool(re.search(r'--(?:status|apply-job)\b',command,re.I))
                if is_poll and ident not in jobs:continue
                record=jobs.get(ident,{'job_id':ident,'origin_log':log.name})
                # A completed status can include the entire station inventory.
                # Keep the measured decision summary here; the artifact retains
                # full evidence and the coach already carries its latest result.
                compact={k:v for k,v in result.items() if k!='result'}
                if isinstance(result.get('result'),dict):
                    compact['result']={k:v for k,v in result['result'].items() if k in (
                        'mode','recorded_time','recorded_layout','candidate_layout','elapsed_sim_seconds',
                        'customer_shipments','shipments_in_forecast','matched_baseline_shipments','forecast_shipment_delta',
                        'simulation_sources','matched_verdict','customer_shipments_by_window')}
                record.update({'last_observed_log':log.name,'observed_status':result.get('status'),
                    'result':sanitized(compact),'completion_verified':False,
                    'notice':'Observed durable job evidence, not a claim of current liveness. Inspect its native status and completed forecast identity, source hashes and full horizon before commissioning or launching a duplicate.'})
                for key in ('status_command','apply_command','progress','provenance','candidate_file','candidate_sha256','candidate_layout','recorded_layout','simulation_sources'):
                    if key in result:record[key]=sanitized(result[key])
                jobs.pop(ident,None);jobs[ident]=record
    return reconcile_job_receipts(state,list(jobs.values())[-3:])

def reconcile_job_receipts(state,records):
    """Read terminal receipts for known owned jobs; never launch or poll processes.

    Native terminal output can truncate a completed job's large JSON result.
    Its atomic local manifest and hash-verified result remain authoritative for
    completion, whereas a prior native 'running' observation is only history.
    """
    for record in records:
        ident=record.get('job_id','')
        if not re.fullmatch(r'[0-9a-f]{24}',ident):continue
        folder=Path(state)/'factory-forecast-jobs'/ident
        manifest=folder/'job.json'
        if folder.is_symlink() or manifest.is_symlink():continue
        try:
            if manifest.stat().st_size>256000:continue
            job=json.loads(manifest.read_text(encoding='utf-8'))
            if not isinstance(job,dict):continue
            if job.get('job_id')!=ident or job.get('worker')!='windows-01' or job.get('status') not in ('complete','held','failed'):continue
            result=None
            if job['status']=='complete':
                artifact=folder/'result.json'
                if artifact.is_symlink() or artifact.stat().st_size>8*1024*1024:continue
                raw=artifact.read_bytes()
                if hashlib.sha256(raw).hexdigest()!=job.get('result_sha256'):continue
                result=json.loads(raw)
                if not isinstance(result,dict):continue
                if (result.get('forecast_job_id')!=ident or result.get('candidate_sha256')!=job.get('candidate_sha256') or
                    result.get('simulation_sources')!=job.get('simulation_sources') or result.get('elapsed_sim_seconds')!=job.get('seconds')):continue
            observed={k:job[k] for k in ('job_id','status','candidate_file','candidate_sha256','candidate_layout','recorded_layout',
                'simulation_sources','seconds','created_at','recorded_time','heartbeat_at','progress','process','error','applied_decision') if k in job}
            observed.update(mode='forecast_job',status_command='forecast.cmd --status '+ident)
            if result is not None:
                observed['result']={k:result[k] for k in ('recorded_time','recorded_layout','candidate_layout','elapsed_sim_seconds',
                    'customer_shipments','shipments_in_forecast','matched_baseline_shipments','forecast_shipment_delta',
                    'simulation_sources','snapshot_source_parity','matched_verdict') if k in result}
                observed['apply_command']='forecast.cmd --apply-job '+ident+' --max-capital-usd YOUR_CHOSEN_CEILING'
            record.update(last_native_observed_status=record.get('observed_status'),observed_status=job['status'],
                status_source='owned_durable_job_receipt',receipt_observed_at=time.time(),result=sanitized(observed),
                completion_verified=result is not None,
                notice='Verified owned terminal receipt, not current process liveness or proof that a factory change installed. Before any apply, current runtime, candidate, floor, controls and affordability must still pass the guarded tool.')
            for key in ('progress','candidate_file','candidate_sha256','candidate_layout','recorded_layout','simulation_sources'):
                if key in observed:record[key]=sanitized(observed[key])
        except (OSError,ValueError,TypeError,KeyError):continue
    return records

def redact(s):
    s=re.sub(r'(?i)(Bearer\s+)[^\s"\x27]+',r'\1[redacted]',str(s))
    return re.sub(r'''(?i)((?:["']?(?:api[_-]?key|password|token)["']?)\s*[=:]\s*)(?:"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|[^\s,}]+)''',r'\1[redacted]',s)

def terminal_evidence(raw):
    """Unwrap native terminal envelopes without losing nested failure status."""
    codes=[];statuses=[];errors=[];visited=0
    decoder=json.JSONDecoder()
    def unwrap(value,depth=0):
        nonlocal visited
        visited+=1
        if depth>6 or visited>64:return str(value)
        suffix=''
        if isinstance(value,str):
            # Native terminal adapters append loop warnings after a JSON
            # envelope. Decode its prefix and retain the warning as evidence.
            text=value.lstrip()
            try:
                decoded,end=decoder.raw_decode(text)
                suffix=text[end:].strip()
                value=decoded
            except ValueError:return value
        if isinstance(value,dict):
            fields=[key for key in ('output','stdout','stderr') if value.get(key) is not None]
            if fields or any(key in value for key in ('exit_code','returncode')):
                for key in ('exit_code','returncode'):
                    if type(value.get(key)) is int:codes.append(value[key])
                if value.get('status') is not None:statuses.append(value['status'])
                if value.get('error'):errors.append(str(value['error']))
                parts=[unwrap(value[key],depth+1) for key in fields]
                body='\n'.join(parts) if parts else json.dumps(value)
            else:body=json.dumps(value)
        else:body=str(value)
        return body+('\n'+suffix if suffix else '')
    body=unwrap(raw)
    metadata={}
    if codes:metadata['exit_code']=next((code for code in reversed(codes) if code),codes[-1])
    if statuses:metadata['status']=statuses[-1]
    if errors:metadata['terminal_error']=redact('; '.join(errors))[:600]
    if (any(codes) or errors or any(status in ('error','failed','timeout','timed_out') for status in statuses)
            or re.search(r'(?i)\b(?:command timed out|timed out after)\b',body)):
        metadata['diagnostic_failure']=True
    if 124 in codes or re.search(r'(?i)\b(?:command timed out|timed out after)\b',body):
        metadata['timed_out']=True
    warning=re.search(r'\[Tool loop warning:\s*repeated_exact_failure_warning(?:;\s*count=(\d+))?',body,re.I)
    if warning:
        metadata['repeated_failure_warning']=True
        metadata['diagnostic_failure']=True
        if warning.group(1):metadata['repeated_failure_count']=int(warning.group(1))
    return body,metadata


def unwrap_output(raw):
    return terminal_evidence(raw)[0]

def decode_result(body):
    dec=json.JSONDecoder()
    for match in re.finditer(r'\{',body):
        try:
            data,_=dec.raw_decode(body[match.start():])
            if isinstance(data,dict) and (any(k in data for k in ('mode','matched_verdict','source_layout','installed_cost','decision')) or data.get('error')):return data
        except ValueError:pass
    raise ValueError('Text result')

def _decision_records(state,max_logs=3):
    for log in _recent_logs(state,max_logs):
        calls={}
        for line in _event_lines(log):
            try:e=json.loads(line).get('event',{})
            except (ValueError,AttributeError):continue
            if not isinstance(e,dict):continue
            cid=e.get('tool_call_id')
            if e.get('type')=='tool_use':
                args=e.get('input',{})
                if not isinstance(args,dict):continue
                command=args.get('command','')
                if isinstance(command,str) and re.search(r'(?:quote|forecast|place|check|diagnose)\.cmd\b',command,re.I):calls[cid]=args
            elif e.get('type')=='tool_result' and cid in calls:
                raw=e.get('output','');body,metadata=terminal_evidence(raw)
                row={'log':log.name,'command':redact(calls[cid]['command'])[:600],'native_reported_error':bool(e.get('is_error',False))}
                options=sanitized({k:calls[cid][k] for k in _TERMINAL_OPTIONS if k in calls[cid]})
                if options:row['terminal_options']=options
                row.update(metadata)
                # Shell pipelines commonly report tail/head success even when
                # the validator itself exited nonzero. Preserve that distinction.
                if re.search(r'(?m)^(?:Traceback \(most recent call last\):|QUOTE UNAVAILABLE:|REJECT[ \t]+\S|Active tool/runtime provenance changed;|[\w./\\-]+: error:|(?:ValueError|RuntimeError|KeyError|TypeError):)',body):
                    row['diagnostic_failure'] = True
                row['reported_error']=bool(row['native_reported_error'] or row.get('diagnostic_failure'))
                try:
                    data=decode_result(body)
                    keep={k:data[k] for k in ('mode','source_layout','recorded_layout','candidate_layout','decision','elapsed_sim_seconds','error',
                          'job_id','status','status_command','apply_command','progress','provenance','candidate_file','candidate_sha256','simulation_sources') if k in data}
                    if 'installed_cost' in data:keep['installed_cost']=data['installed_cost']
                    if 'matched_verdict' in data:
                        keep['matched_verdict']={k:v for k,v in data['matched_verdict'].items() if k in ('decision','baseline_customer_units','candidate_customer_units','baseline_units','candidate_units','quoted_capital_usd',
                            'criterion','improved','baseline_flow','candidate_flow','flow_comparison','flow_improvement','continuity_horizon_required_s','reason')}
                    row['observed_result']=sanitized(keep)
                    if data.get('error'):
                        row['diagnostic_failure']=True
                        row['reported_error']=True
                except (ValueError,TypeError,AttributeError):row['result_format']='terminal_text'
                # Preserve actual diagnostic text even when JSON is absent or truncated.
                clean=redact(body)
                row['output_excerpt']=clean if len(clean)<=1600 else clean[:800]+'\n[Middle omitted; inspect saved result.]\n'+clean[-800:]
                yield row


def observed_decisions(state):
    return list(_decision_records(state))[-6:]


def recent_tool_failures(state):
    """Keep distinct observed rejections after later successful diagnostic calls."""
    failures={}
    for row in _decision_records(state,max_logs=12):
        if not row.get('reported_error'):continue
        key=(row['command'],row.get('output_excerpt',''))
        failures.pop(key,None);failures[key]=row
        if len(failures)>3:failures.pop(next(iter(failures)))
    return {'failures':list(failures.values()),
        'notice':'Historical tool failures, not pending actions or proof a problem still exists. Preserve the exact rejection when evaluating a retry; reconcile its candidate, tool version and conditions with current evidence. Later successful checks alone do not resolve an earlier rejected proposal.'}

def observation_only_streak(state):
    # Compatibility only; the new coach does not replace worker-authored handoffs.
    return 0
