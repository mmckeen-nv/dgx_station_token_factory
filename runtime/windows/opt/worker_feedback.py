"""Operator-owned runtime notices consumed at the next inference boundary."""
from pathlib import Path
ROOT=Path('__DGX_STATE_ROOT__/workers')
def apply(worker,body):
 if not isinstance(worker,str) or '/' in worker or '..' in worker:return
 p=ROOT/worker/'state/operator-feedback.txt'
 try:text=p.read_text()[:6000].strip()
 except OSError:return
 if not text:return
 messages=body.get('messages')
 if not isinstance(messages,list):return
 notice='\n\n[Current operator runtime notice; tools and observed blockers, not completed worker work]\n'+text
 # Preserve the last tool message and all original content. Admission checks the resulting context.
 if messages and messages[0].get('role')=='system' and isinstance(messages[0].get('content'),str):
  messages[0]={**messages[0],'content':messages[0]['content']+notice}
 else:messages.insert(0,{'role':'system','content':notice})
 require_audit_read(worker,messages)

def require_audit_read(worker,messages):
 if worker not in ('ubuntu-01','ubuntu-02'):return
 completed={m.get('tool_call_id') for m in messages if m.get('role')=='tool' and m.get('content') not in ('','(see attached image)')}
 for m in messages:
  for call in m.get('tool_calls',[]) or []:
   if call.get('id') in completed and 'AUDIT-FEEDBACK.md' in str(call.get('function',{}).get('arguments','')):return
 notice='Operator runtime update: before further publication, read /workspace/AUDIT-FEEDBACK.md with your file or terminal tool and address the factual runtime or validation issue it records. Continue designing and executing your own work; no solution has been built for you.'
 if not messages or messages[-1].get('content')!=notice:messages.append({'role':'user','content':notice})
