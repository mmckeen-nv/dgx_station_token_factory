"""Pinned Switchyard Stage decision over complete native tool history."""
import asyncio,json,sys
from pathlib import Path
SITE=Path('__DGX_LINUX_HOME__/work/flint-beam-routing-20261027/switchyard-venv/lib/python3.12/site-packages')
if SITE.exists():sys.path.insert(0,str(SITE))

def blocks(content):
 if content is None:return []
 if isinstance(content,str):return [{'type':'text','text':content}]
 return [{'type':'text','text':x.get('text','') if isinstance(x,dict) else str(x)} for x in content]
def normalize(data):
 out=[]
 for m in data.get('messages',[]):
  role=m.get('role','user');content=blocks(m.get('content'))
  if role=='tool':content=[{'type':'tool_result','tool_call_id':m.get('tool_call_id',''),'content':content,'is_error':m.get('is_error')}]
  else:
   for t in m.get('tool_calls') or []:
    f=t.get('function',{});a=f.get('arguments','{}')
    try:a=json.loads(a) if isinstance(a,str) else a
    except ValueError:a={'unparsed':a}
    content.append({'type':'tool_call','id':t.get('id',''),'name':f.get('name',''),'arguments':a})
  out.append({'role':role,'content':content})
 return {'model':'swarm-auto-128k','messages':out}
async def _choose(data,session):
 from switchyard.libsy import algorithms,Step
 algorithm=algorithms.stage_router(picker='efficient_first',confidence_threshold=.5,recent_window=3)
 models={'efficient':['flint'],'capable':['beam'],'any':['flint','beam']}
 async for step in algorithm.run_stream(normalize(data),models,headers={'x-switchyard-session-id':session}):
  if isinstance(step,Step.Done):
   meta=step.outcome.metadata
   return {'target':step.outcome.selected_model_ids[0],'algorithm':getattr(meta,'algorithm','stage_router'),'evidence':getattr(meta,'evidence',None)}
  raise RuntimeError('Unexpected judge call in routing-only Stage configuration')
 raise RuntimeError('Switchyard returned no routing decision')
def choose(data,session):return asyncio.run(_choose(data,session))
