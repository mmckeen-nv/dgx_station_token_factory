"""Independent, read-only evidence checks for opencode-05. No research design or solver execution."""
import hashlib,json,math,pathlib,statistics
from PIL import Image
C=299792458.0
class GateError(ValueError):pass

def require(condition,message):
 if not condition:raise GateError(message)
def file(root,name):
 require(isinstance(name,str),'Artifact reference must be a relative path string')
 p=pathlib.PurePosixPath(name);require(not p.is_absolute() and '..' not in p.parts,'Unsafe artifact path')
 f=root.joinpath(*p.parts);require(f.is_file() and f.resolve().is_relative_to(root.resolve()) and not any(root.joinpath(*p.parts[:i]).is_symlink() for i in range(1,len(p.parts)+1)),'Missing/escaped artifact: '+name)
 require(f.stat().st_size<=32*1024**2,'Artifact exceeds32MiB: '+name);return f
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def load(root,name):return json.loads(file(root,name).read_text())
def close(a,b,tol=1e-6):return isinstance(a,(int,float)) and not isinstance(a,bool) and math.isfinite(a) and abs(a-b)<=tol

def ground(city,x,y):
 t=city.get('terrain')
 if not t:return city.get('ground',{}).get('z_m',0)
 x0,y0,x1,y1=t['bounds'];nx,ny=t['nx'],t['ny'];require(x0<=x<=x1 and y0<=y<=y1,'Receiver outside terrain')
 u=(x-x0)/(x1-x0)*(nx-1);v=(y-y0)/(y1-y0)*(ny-1);i=min(nx-2,int(u));j=min(ny-2,int(v));fx,fy=u-i,v-j;h=t['heights_m']
 return ((1-fx)*h[j][i]+(fx-fy)*h[j][i+1]+fy*h[j+1][i+1]) if fy<=fx else ((1-fy)*h[j][i]+fx*h[j+1][i+1]+(fy-fx)*h[j+1][i])

def cap_hit(result):
 g=result.get('solver',{}).get('candidate_generation');require(isinstance(g,dict) and g.get('method')=='stored-candidate-slots-v2','Run lacks corrected actual candidate-cap diagnostics; reproduce your config with tool1.2.1 or later')
 return bool(g.get('capacity_reached_batches',0) or any(t.get('capacity_reached') for t in g.get('per_transmitter',[])))

def run(root,result_path,config_path,city_path):
 r=load(root,result_path);cfg=load(root,config_path);city=load(root,city_path);h=r.get('input_hashes',{})
 require(h.get('city_file_sha256')==sha(file(root,city_path)),'Result city hash does not match: '+result_path)
 require(h.get('config_file_sha256')==sha(file(root,config_path)),'Result config hash does not match: '+result_path)
 require(city.get('geometry_revision')=='source-vertical-occupancy-v2' and r.get('geometry_revision')==city['geometry_revision'],'Deprecated city geometry in '+result_path)
 s=r.get('solver',{});require(s.get('backend')=='llvm_ad_mono_polarized' and s.get('threads')==4 and s.get('geometry_version')==2,'Run is not current CPU geometry instrument output: '+result_path)
 require(r.get('transmitters')==cfg.get('transmitters'),'Saved transmitter settings differ from config')
 require([(x['id'],x['position_m']) for x in r['receivers']]==[(x['id'],x['position_m']) for x in cfg['receivers']],'Saved receiver settings differ from config')
 for key in ['max_depth','samples_per_src','max_num_paths_per_src','specular_reflection','refraction','diffraction','seed']:require(s.get(key)==cfg.get('solver',{}).get(key),'Saved solver settings differ from config: '+key)
 require(r.get('frequency_hz')==cfg.get('frequency_hz'),'Saved frequency differs from config')
 txs={x['id']:x for x in r['transmitters']};total=0;agls=[];delay_error=0
 for rx in r['receivers']:
  agls.append(rx['position_m'][2]-ground(city,*rx['position_m'][:2]));links=rx['links'];total+=sum(x['path_count'] for x in links)
  available=[x for x in links if x['received_power_dbm'] is not None]
  expected=max((x['received_power_dbm'] for x in available),default=None)
  require((expected is None and rx['received_power_dbm'] is None) or (expected is not None and close(rx['received_power_dbm'],expected)),'Receiver aggregate disagrees with links: '+rx['id'])
  sums={}
  for ray in rx['paths']:
   vertices=ray['vertices_m'];require(vertices[0]==txs[ray['tx_id']]['position_m'] and vertices[-1]==rx['position_m'],'Path endpoints differ from device coordinates')
   require(len(vertices)==len(ray['interaction_types'])+2 and all(len(p)==3 and all(isinstance(v,(float,int)) and math.isfinite(v) for v in p) for p in vertices),'Invalid saved path geometry')
   distance=sum(math.dist(a,b) for a,b in zip(vertices,vertices[1:]));error=abs(distance-C*ray['delay_s']);delay_error=max(delay_error,error);require(error<=.03,'Path delay/length disagrees by more than3cm numerical tolerance')
   gain=ray['power_gain_linear'];require(gain>0 and close(ray['loss_db'],-10*math.log10(gain),1e-5),'Path gain/loss units disagree');sums[ray['tx_id']]=sums.get(ray['tx_id'],0)+gain
  for link in links:
   gain=link['power_gain_linear'];expected=txs[link['tx_id']]['power_dbm']+10*math.log10(gain) if gain>0 else None
   require((expected is None and link['received_power_dbm'] is None) or (expected is not None and close(link['received_power_dbm'],expected,1e-5)),'Link power/gain units disagree')
   exported=sums.get(link['tx_id'],0);require(exported<=gain*(1+1e-6)+1e-30,'Exported path power exceeds full link power')
   if not r.get('visualization',{}).get('is_subset'):require(abs(exported-gain)<=max(gain*1e-6,1e-30),'Unsubsampled path powers do not sum to link gain')
 require(total==s['path_count'],'Computed path total disagrees with link counts')
 return {'raw':r,'config':cfg,'path':result_path,'hash':sha(file(root,result_path)),'run_id':r['run_id'],'receiver_count':len(r['receivers']),'receivers_with_paths':sum(x['received_power_dbm'] is not None for x in r['receivers']),'computed_paths':total,'min_rx_agl_m':min(agls),'max_rx_agl_m':max(agls),'candidate_cap_reached':cap_hit(r),'max_delay_residual_m':delay_error}

def compare(a,b):
 ar=a['raw'];br=b['raw'];require([(x['id'],x['position_m']) for x in ar['receivers']]==[(x['id'],x['position_m']) for x in br['receivers']],'Comparison receiver coordinates differ; cannot claim same-location gain')
 deltas=[];changed=0
 for x,y in zip(ar['receivers'],br['receivers']):
  px,py=x['received_power_dbm'],y['received_power_dbm'];changed+=(px is None)!=(py is None)
  if px is not None and py is not None:deltas.append(py-px)
 return {'matched_receiver_count':len(ar['receivers']),'paired_finite_count':len(deltas),'median_power_delta_db':statistics.median(deltas) if deltas else None,'max_abs_power_delta_db':max(map(abs,deltas),default=None),'changed_path_availability_count':changed}

def check(root):
 root=pathlib.Path(root);exp=load(root,'experiment.json');require(exp.get('worker')=='opencode-05' and exp.get('task')==root.name,'Radio gate identity mismatch')
 missing=[]
 if not isinstance(exp.get('configs'),dict) or not set(exp.get('configs',{}))>={'baseline','candidate'}:missing.append('experiment.configs needs baseline/candidate relative config paths')
 for name in ['analysis.json','preview.render.json','preview.png','execution.json']:
  if not (root/name).is_file():missing.append('missing '+name)
 require(not missing,'Release incomplete: '+'; '.join(missing)+'. Read RADIO-RELEASE.md; generate real evidence, not placeholder files.')
 configs=exp.get('configs',{});require(set(configs)>={'baseline','candidate'},'Add experiment.configs={baseline:relative config path,candidate:relative config path}; preserve your choices')
 primary={role:run(root,exp[role],configs[role],exp['city']) for role in ['baseline','candidate']};a,b=primary['baseline'],primary['candidate'];require(a['run_id']!=b['run_id'],'Baseline/candidate replay the same run')
 facts=compare(a,b);analysis=load(root,'analysis.json');required={**facts,**{role+'_'+k:primary[role][k] for role in primary for k in ['receiver_count','receivers_with_paths','computed_paths','min_rx_agl_m','max_rx_agl_m']}}
 for key,value in required.items():require(analysis.get(key) is None if value is None else close(analysis.get(key),value,1e-5),'analysis.json claim disagrees with saved raw data: '+key)
 studies=analysis.get('convergence',[]);require(isinstance(studies,list) and studies,'analysis.convergence must list at least one actual numerical refinement study, bound to a primary branch')
 statuses={}
 for conv in studies:
  branch=conv.get('branch');require(branch in primary,'Convergence branch must be baseline or candidate');refs=conv.get('runs',[]);require(isinstance(refs,list) and len(refs)==2,'Each convergence study needs two actual result/config references')
  runs=[run(root,x['result'],x['config'],exp['city']) for x in refs];c,d=runs;knobs=['samples_per_src','max_num_paths_per_src','max_depth'];anchor=primary[branch]['config']
  for item in runs:
   for key in ['transmitters','receivers','frequency_hz']:require(item['config'].get(key)==anchor.get(key),'Convergence study changes primary physical inputs: '+key)
   for key in ['tx_pattern','rx_pattern']:require(item['config'].get(key,'iso')==anchor.get(key,'iso'),'Convergence study changes primary antenna pattern: '+key)
   for key in ['specular_reflection','refraction','diffraction']:require(item['config']['solver'][key]==anchor['solver'][key],'Convergence study changes primary mechanism: '+key)
  require(any(c['config']['solver'][key]!=d['config']['solver'][key] for key in knobs),'Convergence runs have identical numerical budgets')
  cf=compare(c,d)
  for key in ['paired_finite_count','max_abs_power_delta_db','changed_path_availability_count']:
   value=cf[key];require(conv.get(key) is None if value is None else close(conv.get(key),value,1e-5),'Convergence claim disagrees with raw results: '+key)
  require(conv.get('status') in ['converged','not_converged','inconclusive'],'Convergence status must be converged, not_converged or inconclusive')
  require(len(str(conv.get('limitations','')))>=30,'Convergence limitations are too generic: describe what your observed refinement does and does not establish; a changed budget alone is not an uncertainty assessment')
  if conv['status']=='converged':
   tolerance=conv.get('tolerance_db');require(isinstance(tolerance,(float,int)) and 0<tolerance<=3 and len(str(conv.get('tolerance_rationale','')))>=30,'Converged claim needs a justified tolerance<=3dB; otherwise retain inconclusive status')
   require(cf['paired_finite_count']>=3 and cf['max_abs_power_delta_db']<=tolerance and cf['changed_path_availability_count']==0 and not any(x['candidate_cap_reached'] for x in runs),'Converged claim contradicted by deltas, availability or candidate truncation')
  statuses[branch]=conv['status']
 require(analysis.get('status') in ['inconclusive','supported'],'analysis.status must be inconclusive or supported')
 if analysis['status']=='supported':require(all(statuses.get(role)=='converged' and not primary[role]['candidate_cap_reached'] for role in primary),'Supported comparison needs demonstrated convergence for BOTH primary branches and no candidate truncation')
 import ast
 source_name=analysis.get('source');require(isinstance(source_name,str) and source_name.startswith('src/') and source_name.endswith('.py'),'analysis.source must name your editable Python raw-data analysis under src/')
 source=file(root,source_name);require(any(x.get('path')==source_name and x.get('sha256')==sha(source) for x in exp.get('sources',[])),'Bind the actual analysis implementation hash in experiment.sources')
 tree=ast.parse(source.read_text());nodes=list(ast.walk(tree));has_read=any(isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute) and n.func.attr in ['load','loads','read_text','read_bytes'] for n in nodes);has_traversal=any(isinstance(n,(ast.For,ast.ListComp,ast.DictComp,ast.GeneratorExp)) for n in nodes)
 require(has_read and has_traversal,'Analysis source is a placeholder: preserve your actual raw-data loading/comparison implementation; print(done) is not evidence')
 if 'receiver_height_agl_m' in exp:
  h=exp['receiver_height_agl_m'];require(all(close(primary[role][k],h,.001) for role in primary for k in ['min_rx_agl_m','max_rx_agl_m']),'Declared receiver AGL differs from exact terrain; fix your config using bulk probes or qualify the height claim')
 receipt=load(root,'preview.render.json');require(receipt.get('renderer')=='Mitsuba CPU optical scene renderer' and receipt.get('backend')=='llvm_ad_rgb' and receipt.get('geometry_revision')=='source-vertical-occupancy-v2','Use actual current CPU render-preview, not a placeholder PNG')
 require(receipt.get('png_sha256')==sha(file(root,'preview.png')) and receipt.get('city_sha256')==sha(file(root,exp['city'])),'Preview image/scene receipt hashes disagree')
 observed={(x.get('run_id'),x.get('sha256')) for x in receipt.get('source_results',[])};require(all((v['run_id'],v['hash']) in observed for v in primary.values()),'Preview receipt does not bind both current raw results')
 with Image.open(file(root,'preview.png')) as image:
  require(image.size==tuple(receipt.get('resolution',[])) and 400<=image.width<=1600 and 300<=image.height<=1000,'Preview resolution/receipt mismatch; supported rendered pixel bound is400..1600 by300..1000')
  small=image.convert('RGB').resize((128,96));require(len(set(small.get_flattened_data()))>=128,'Preview is blank or lacks actual scene detail')
 execution=load(root,'execution.json');logs='\n'.join(file(root,x).read_text(errors='replace')[-50000:] for x in execution.get('logs',[]));require(all(load(root,x['result'])['run_id'] in logs for conv in studies for x in conv['runs']) and all(v['run_id'] in logs for v in primary.values()),'Actual solver stdout run IDs missing from execution logs; reproduce your configs with saved stdout/stderr')
 return {'scope':'Independent numerical/evidence gate; not site calibration or scientific certification','status':analysis['status'],'comparison':required,'convergence_status':statuses,'raw_hashes':{v['path']:v['hash'] for v in primary.values()},'preview_sha256':receipt['png_sha256']}

if __name__=='__main__':
 import sys
 try:print(json.dumps({'passed':True,'receipt':check(pathlib.Path(sys.argv[1] if len(sys.argv)>1 else '.'))},indent=2))
 except Exception as e:print('RADIO_GATE_FAILED: '+str(e),file=sys.stderr);raise SystemExit(1)
