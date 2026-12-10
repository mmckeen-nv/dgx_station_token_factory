#!/usr/bin/env python3
"""Run real text/tool canaries on installed local models; never starts a model."""
import argparse,hashlib,json,sys,time,urllib.request
from pathlib import Path
from installer import atomic_json,config_read,digest

def request(url,payload=None,token=None):
 headers={'Content-Type':'application/json'}
 if token:headers['Authorization']='Bearer '+token
 req=urllib.request.Request(url,data=json.dumps(payload).encode() if payload is not None else None,headers=headers)
 with urllib.request.urlopen(req,timeout=180) as r:return json.load(r)

def probe(base,model,token=None,transport=None):
 send=transport or (lambda payload:request(base+'/chat/completions',payload,token))
 messages=[{'role':'user','content':'Reply with the word READY.'}]
 r=send({'model':model,'messages':messages,'max_tokens':128,'temperature':0})
 if not str(r['choices'][0]['message'].get('content') or '').strip():raise RuntimeError('Text canary returned no visible answer')
 tool={'type':'function','function':{'name':'sum_numbers','description':'Add two integers.','parameters':{'type':'object','properties':{'a':{'type':'integer'},'b':{'type':'integer'}},'required':['a','b'],'additionalProperties':False}}}
 messages=[{'role':'user','content':'Use sum_numbers to add 2 and 3. You must call the tool.'}]
 r=send({'model':model,'messages':messages,'tools':[tool],'tool_choice':{'type':'function','function':{'name':'sum_numbers'}},'max_tokens':512,'temperature':0})
 m=r['choices'][0]['message'];calls=m.get('tool_calls',[])
 if len(calls)!=1 or calls[0]['function']['name']!='sum_numbers':raise RuntimeError('Tool canary did not return exactly one expected tool call')
 call=calls[0];args=json.loads(call['function']['arguments'])
 if args!={'a':2,'b':3}:raise RuntimeError('Tool arguments failed validation')
 messages += [m,{'role':'tool','tool_call_id':call['id'],'content':'5'}]
 r=send({'model':model,'messages':messages,'tools':[tool],'tool_choice':'none','max_tokens':512,'temperature':0})
 answer=str(r['choices'][0]['message'].get('content') or '')
 if '5' not in answer:raise RuntimeError('Tool-result follow-up failed')
 return {'requested_model':model,'reported_model':r.get('model'),'text':True,'tool_arguments':True,'tool_result_followup':True}

def main():
 p=argparse.ArgumentParser();p.add_argument('--config',type=Path,required=True);a=p.parse_args();c=config_read(a.config);root=Path(c['root'])
 if c['role']!='core':raise RuntimeError('Qualify from the core after both Beam ranks and Flint are healthy')
 checks={}
 for key,base,model in [('muse','http://__DGX_LOOPBACK__:8007/v1','muse-glimmer-nvfp4'),('beam','http://__DGX_LOOPBACK__:8005/v1','reflection/Beam-1.0-501B-A23B-NVFP4')]:
  available={x['id'] for x in request(base+'/models')['data']}
  if model not in available:raise RuntimeError('Unexpected loaded model: '+key)
  checks[key]=probe(base,model);print(key+' text and tool round-trip passed',flush=True)
 tokens=json.loads((root/'work/vm-workloads-20261028/model-tokens.json').read_text())
 routing=root/'work/flint-beam-routing-20261027/routing-config.json';before=json.loads(routing.read_text());enabled={**before,'enabled':True};atomic_json(routing,enabled)
 try:
  checks['vm_router']=probe('http://__DGX_LOOPBACK__:41082/v1','reflection/Beam-1.0-501B-A23B-NVFP4',tokens['01'])
  fleet=root/'work/autonomous-fleet-20261027';router=routing.parent
  sys.path[:0]=[str(fleet),str(router),str(router/'switchyard-venv/lib/python3.12/site-packages'),str(root/'work/cloud-upgrade-20261028/tokenizer-venv/lib/python3.12/site-packages')]
  from flint_router import open_request
  from context_budget import admit
  def native(payload):
   with open_request({'id':'installer-qualification','task':'text-tools','case_failures':0},payload,admit(payload)) as response:return json.loads(response.read())
  checks['native_adapter']=probe('', 'reflection/Beam-1.0-501B-A23B-NVFP4',transport=native)
 except BaseException:atomic_json(routing,before);raise
 atomic_json(router/'private-routing/adapter-ready.json',{'at':time.time(),'fleet':True,'vm':True,'evidence':'Installed native adapter text/tool round trips and authenticated VM gateway text/tool round trips','flint_router_sha256':digest(fleet/'flint_router.py'),'routed_transport_sha256':digest(router/'routed_transport.py'),'full_fleet_load_test':False})
 atomic_json(root/'qualification.json',{'schema':1,'at':time.time(),'local_text_and_tools':True,'manifest_sha256':json.loads((root/'.installer-owner.json').read_text())['manifest_sha256'],'site_sha256':digest(root/'site.json'),'checks':checks,'proves_128k_30_concurrency':False,'proves_gpu_training':False})
 print('Local text/tool and VM gateway qualification passed. Workers remain paused until explicitly activated.')
if __name__=='__main__':main()
