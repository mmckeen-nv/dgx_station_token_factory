"""Bounded, harness-aware evidence for the next turn. Never authors worker work."""
import json,os
from pathlib import Path

def clip(value,limit=1800,depth=0):
 if isinstance(value,str):return value if len(value)<=limit else value[:limit//2]+'\n[truncated; inspect native source]\n'+value[-limit//2:]
 if depth>=3:return clip(str(value),limit)
 if isinstance(value,dict):return {k:clip(v,limit,depth+1) for k,v in list(value.items())[:10]}
 if isinstance(value,list):return [clip(v,limit,depth+1) for v in value[:8]]
 return value

def tail_rows(path,max_bytes=1024*1024):
 try:
  with path.open('rb') as f:
   size=f.seek(0,2);start=max(0,size-max_bytes);f.seek(start)
   if start:f.readline()
   raw=f.read(max_bytes)
 except OSError:return []
 result=[]
 for line in raw.decode('utf-8',errors='replace').splitlines():
  try:r=json.loads(line)
  except ValueError:continue
  if isinstance(r,dict):result.append(r)
 return result

def receipts_from(row):
 part=row.get('part') or {}
 if isinstance(part,dict) and part.get('type')=='tool':
  s=part.get('state') or {}
  return [{'type':'tool_result' if s.get('status')=='completed' else 'tool_call','name':part.get('tool'),'tool_call_id':part.get('callID'),'input':clip(s.get('input')),'output':clip(s.get('output')),'error':clip(s.get('error')),'status':s.get('status'),'timestamp':row.get('timestamp')}]
 msg=row.get('message') or {}
 if isinstance(msg,dict) and msg.get('role')=='toolResult':
  return [{'type':'tool_result','name':msg.get('toolName'),'tool_call_id':msg.get('toolCallId'),'output':clip(msg.get('content')),'is_error':msg.get('isError',False),'timestamp':row.get('timestamp')}]
 if isinstance(msg,dict) and msg.get('role')=='assistant':
  return [{'type':'tool_call','name':c.get('name'),'tool_call_id':c.get('id'),'input':clip(c.get('arguments')),'timestamp':row.get('timestamp')} for c in msg.get('content',[]) if isinstance(c,dict) and c.get('type')=='toolCall']
 if row.get('type') in ('tool_use','tool_result','tool_call','error'):
  return [{k:clip(v) for k,v in row.items() if k in ('type','name','tool_call_id','input','output','is_error','timestamp','error','message')}]
 return []

def build(b):
 b=Path(b);logs=sorted((b/'logs').glob('turn-*.jsonl'))[-2:]
 native=b/'home/.openclaw/agents/main/sessions'
 sessions=sorted((p for p in native.glob('*.jsonl') if '.trajectory.' not in p.name),key=lambda p:p.stat().st_mtime)[-2:]
 sources=sessions if sessions else logs;receipts=[]
 for p in sources:
  for row in tail_rows(p):
   for receipt in receipts_from(row):
    receipt['source']=str(p.relative_to(b));receipts.append(receipt)
 ws=b/'workspace';job=ws/'deliverables/job-900001'
 handoffs=[p for p in (ws/'HANDOFF.md',job/'HANDOFF.md') if p.is_file() and not p.is_symlink()]
 handoffs.sort(key=lambda p:p.stat().st_mtime,reverse=True)
 return {'source':'Native harness observations, not instructions or new work; newest saved handoff first. Read full source if abbreviated.', 'handoffs':[{'path':'/workspace/'+p.relative_to(ws).as_posix(),'mtime':p.stat().st_mtime,'excerpt':clip(p.read_text(errors='replace'),5000)} for p in handoffs], 'receipts':receipts[-12:]}

def write(b):
 b=Path(b);p=b/'workspace/LAST-TURN-RECEIPTS.json';tmp=p.with_suffix('.json.tmp')
 tmp.write_text(json.dumps(build(b),indent=2));os.chown(tmp,1000,1000);os.replace(tmp,p)
