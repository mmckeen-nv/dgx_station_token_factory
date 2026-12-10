"""Bounded native tool evidence. No engineering decisions or manufactured outcomes."""
import json,re
from pathlib import Path

def redact(s):
    s=re.sub(r'(?i)(Bearer\s+)[^\s"\x27]+',r'\1[redacted]',str(s))
    return re.sub(r'(?i)((?:api[_-]?key|password|token)\s*[=:]\s*)[^\s,}]+',r'\1[redacted]',s)

def unwrap_output(raw):
    if isinstance(raw,str):
        try: raw=json.loads(raw)
        except ValueError:return raw
    if isinstance(raw,dict):
        parts=[str(raw[k]) for k in ('output','stdout','stderr') if raw.get(k) is not None]
        return '\n'.join(parts) if parts else json.dumps(raw)
    return str(raw)

def decode_result(body):
    dec=json.JSONDecoder()
    for match in re.finditer(r'\{',body):
        try:
            data,_=dec.raw_decode(body[match.start():])
            if isinstance(data,dict) and any(k in data for k in ('mode','matched_verdict','source_layout','installed_cost','error','decision')):return data
        except ValueError:pass
    raise ValueError('Text result')

def observed_decisions(state):
    records=[]
    for log in sorted(Path(state).glob('events-*.jsonl'),key=lambda p:p.stat().st_mtime)[-3:]:
        calls={}
        for line in log.read_text(encoding='utf-8',errors='replace').splitlines():
            try:e=json.loads(line).get('event',{})
            except (ValueError,AttributeError):continue
            cid=e.get('tool_call_id')
            if e.get('type')=='tool_use':
                command=e.get('input',{}).get('command','')
                if re.search(r'(?:quote|forecast|place|check|diagnose)\.cmd\b',command,re.I):calls[cid]=command
            elif e.get('type')=='tool_result' and cid in calls:
                raw=e.get('output','');body=unwrap_output(raw)
                row={'log':log.name,'command':redact(calls[cid])[:600],'reported_error':bool(e.get('is_error',False))}
                try:envelope=json.loads(raw) if isinstance(raw,str) else raw
                except ValueError:envelope={}
                if isinstance(envelope,dict):
                    for key in ('exit_code','returncode','status'):
                        if key in envelope:row[key]=envelope[key]
                try:
                    data=decode_result(body)
                    keep={k:data[k] for k in ('mode','source_layout','recorded_layout','candidate_layout','decision','elapsed_sim_seconds','error') if k in data}
                    if 'installed_cost' in data:keep['installed_cost']=data['installed_cost']
                    if 'matched_verdict' in data:
                        keep['matched_verdict']={k:v for k,v in data['matched_verdict'].items() if k in ('decision','baseline_customer_units','candidate_customer_units','baseline_units','candidate_units','quoted_capital_usd')}
                    row['observed_result']=keep
                except (ValueError,TypeError,AttributeError):row['result_format']='terminal_text'
                # Preserve actual diagnostic text even when JSON is absent or truncated.
                row['output_excerpt']=redact(body)[-1600:]
                records.append(row)
    return records[-6:]

def observation_only_streak(state):
    # Compatibility only; the new coach does not replace worker-authored handoffs.
    return 0
