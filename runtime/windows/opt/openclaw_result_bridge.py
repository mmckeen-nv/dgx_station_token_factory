"""Recover only authentic latest tool results lost by already-loaded old harness code.
Remove after the old native turns naturally finish. No results are generated here.
"""
from pathlib import Path
import re
from worker_continuation import tail_rows
ROOT=Path('__DGX_STATE_ROOT__/workers')
PER_RESULT=32000
AGGREGATE=128000

def repair(worker,body):
 if not worker.startswith('openclaw-') or '/' in worker or '..' in worker:return 0
 messages=body.get('messages') or [];wanted={}
 for i in range(len(messages)-1,-1,-1):
  m=messages[i]
  if m.get('role')!='tool':break
  if m.get('content') in ('','(see attached image)') and m.get('tool_call_id'):wanted[m['tool_call_id']]=i
 if not wanted:return 0
 folder=ROOT/worker/'home/.openclaw/agents/main/sessions'
 try:paths=sorted((p for p in folder.glob('*.jsonl') if '.trajectory.' not in p.name),key=lambda p:p.stat().st_mtime)[-2:]
 except OSError:return 0
 restored=0
 for p in reversed(paths):
  for row in reversed(tail_rows(p)):
   m=row.get('message') or {};call=m.get('toolCallId')
   if m.get('role')!='toolResult':continue
   wire_call=call
   if wire_call not in wanted and isinstance(call,str) and re.fullmatch(r'chatcmpl-tool-[0-9a-fA-F]{16,64}',call):
    wire_call=call.replace('-','')
   if wire_call not in wanted:continue
   content=m.get('content') or []
   if not isinstance(content,list) or any(c.get('type')=='image' for c in content if isinstance(c,dict)):continue
   text='\n'.join(c.get('text','') for c in content if isinstance(c,dict) and c.get('type')=='text')
   if not text:continue
   if len(text)>PER_RESULT:
    text=text[:PER_RESULT-80]+'\n[Native tool result truncated at existing32000character harness limit]'
   index=wanted.pop(wire_call);messages[index]={**messages[index],'content':text};restored+=1
 if restored:
  # Same existing harness budget, but trim OLD results rather than newly observed stdout.
  indices=[i for i,m in enumerate(messages) if m.get('role')=='tool' and isinstance(m.get('content'),str)]
  excess=sum(len(messages[i]['content']) for i in indices)-AGGREGATE
  for i in indices:
   if excess<=0:break
   text=messages[i]['content'];drop=min(excess,len(text));messages[i]={**messages[i],'content':text[:-drop] if drop<len(text) else ''};excess-=drop
 return restored
