"""Live local model identity and health, separately checked for each backend."""
import json,time,tomllib,urllib.request,subprocess
from pathlib import Path
import external_routing,station_relay
R=Path(__file__).resolve().parent
# This is the same deployment flag that gates the Qwen systemd service.
GLM_DEDICATED = Path('__DGX_OPT_ROOT__/staging/glm53-mtp/glm-dedicated')
LOCAL_SLOTS = {'glm': 'flint', 'qwen': 'beam'}
_cached=(0,{})
def get(url):
 try:
  if ':18111/' in url:return json.loads(subprocess.check_output(station_relay.curl()+['-f','--max-time','2',station_relay.url(path='/health')])) or {'status':'ok'}
  with urllib.request.urlopen(url,timeout=2) as r:return json.loads(r.read() or b'{}') or {'status':'ok'}
 except Exception:return {}
def snapshot():
 global _cached
 if time.monotonic()-_cached[0]<5:return _cached[1]
 route=tomllib.loads((R/'config/switchyard.toml').read_text());router=get('http://__DGX_LOOPBACK__:18111/health');models=[]
 known={'glm-5.3-flash-nvfp4':('GLM-5.3-Flash','320B','18B'),'qwen3.8-27b-nvfp4':('Qwen3.8','27B','27B')}
 dedicated = GLM_DEDICATED.is_file()
 for target in route['targets'].values():
  client = target['llm_client']
  if client not in LOCAL_SLOTS or (dedicated and client == 'qwen'):
   continue
  ident=target['id'];base=route['llm_clients'][target['llm_client']]['base_url'].rstrip('/');rows=get(base+'/models').get('data',[]);served=next((m for m in rows if m['id']==ident),rows[0] if len(rows)==1 else {});health=get(base.removesuffix('/v1')+'/health');ident=served.get('id',ident);name,size,active=known.get(ident,(ident,'',''))
  models.append({'key':LOCAL_SLOTS[client],'id':ident,'name':name,'total':size,'active':active,'dtype':'NVFP4' if ident in known else '','configured':True,'enabled':True,'available':bool(health and served),'context':served.get('max_model_len'),'maxBatch':32 if ident.startswith('glm') else 8,'source':'NVIDIA publisher model configuration; live vLLM identity'})
 cfg = external_routing.load()
 local_count = sum(m['available'] for m in models)
 cloud_count = sum(m['enabled'] and m['available'] for m in external_routing.model_status(cfg)) if cfg['enabled'] else 0
 targets = local_count + cloud_count
 mode = 'unavailable' if not router or not targets else 'local-passthrough' if targets == 1 and local_count else 'cloud-passthrough' if targets == 1 else 'adaptive-stage-latency'
 selecting = mode == 'adaptive-stage-latency'
 result={'deployment':'windows-dgx-station','routingEnabled':selecting,'router':{'name':'NVIDIA Switchyard','available':bool(router),'mode':mode},'models':models}
 for key in ['flint','beam']:result[key]=next((m for m in models if m['key']==key),{'key':key,'name':'Unconfigured','configured':False,'enabled':False,'available':False})
 _cached=(time.monotonic(),result);return result
