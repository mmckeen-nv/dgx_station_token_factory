#!/usr/bin/env python3
"""CPU-only Sionna RT adapter. No worker experiment choices or network access."""
from __future__ import annotations
import argparse, copy, gc, hashlib, json, math, os, pathlib, re, tempfile, time
os.environ['CUDA_VISIBLE_DEVICES']=''
os.environ.setdefault('MPLBACKEND','Agg')
os.environ.setdefault('DRJIT_LIBLLVM_PATH','/usr/lib/aarch64-linux-gnu/libLLVM.so.19.1')
import mitsuba as mi
mi.set_variant('llvm_ad_mono_polarized')
import drjit as dr
import numpy as np
import shapely
from shapely.geometry import Polygon, Point
from shapely.geometry.polygon import orient
from mesh_envelope import envelope_meshes
from path_export import export_paths
import sionna.rt as rt
from sionna.rt.radio_materials.itu import ITU_MATERIALS_PROPERTIES
BACKEND='llvm_ad_mono_polarized'
TOOL_VERSION='1.2.1'
C=299792458.0
GEOMETRY_REVISION='source-vertical-occupancy-v2'
KNOWN_CITIES={'boston','helsinki','seattle','singapore','tokyo','vancouver'}
NAMES={1:'reflection',2:'diffuse_reflection',4:'refraction',8:'diffraction',16:'sensing'}

def canonical_sha(data):return hashlib.sha256(json.dumps(data,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
def number(v,name,lo=-1e6,hi=1e6):
 if not isinstance(v,(float,int)) or isinstance(v,bool) or not math.isfinite(v) or not lo<=v<=hi:raise ValueError(f'{name} must be finite in [{lo},{hi}]')
 return float(v)
def ident(v):
 if not isinstance(v,str) or not v or len(v)>180:raise ValueError('Missing/invalid identifier')
 return v

def validate_city(city,frequency):
 if city.get('schema_version')!=1 or city.get('units')!='m':raise ValueError('Scene requires schema_version=1 and units=m')
 ident(city.get('id'));bounds=city.get('bounds',[])
 source_city=city['id'] in KNOWN_CITIES or str(city.get('data_release','')).startswith('Overture')
 if source_city and city.get('geometry_revision')!=GEOMETRY_REVISION:raise ValueError('Deprecated city geometry: use the corrected data-v2 path and exact hash listed in READY-CITIES.json. Preserve prior results as deprecated-input evidence; do not relabel or repair the old source.')
 if len(bounds)!=4:raise ValueError('Scene bounds must contain four metric coordinates')
 for x in bounds:number(x,'bounds')
 if bounds[2]<=bounds[0] or bounds[3]<=bounds[1] or max(bounds[2]-bounds[0],bounds[3]-bounds[1])>5000:raise ValueError('Scene bounds must be positive and at most5km wide')
 mats={}
 for m in city.get('materials',[]):
  mid=ident(m.get('id'));typ=m.get('itu_type')
  if mid in mats or typ not in ITU_MATERIALS_PROPERTIES:raise ValueError('Duplicate/unknown material')
  if m.get('provenance') not in ('assumed','source'):raise ValueError('Material provenance is required')
  number(m.get('thickness_m'),'material thickness',.0001,10)
  if not any(a<=frequency/1e9<=b for a,b in ITU_MATERIALS_PROPERTIES[typ]):raise ValueError(f'{typ} has no ITU fit at {frequency/1e9:g}GHz')
  mats[mid]=m
 buildings=[];seen=set()
 if len(city.get('buildings',[]))>5000:raise ValueError('CPU block limit:5000 buildings')
 for b in city.get('buildings',[]):
  bid=ident(b.get('id'))
  if bid in seen:raise ValueError('Duplicate building identifier')
  seen.add(bid)
  for ring in [b.get('footprint',[]),*b.get('holes',[])]:
   if len(ring)<3:raise ValueError('Building rings need at least3 vertices')
   for p in ring:
    if len(p)!=2:raise ValueError('Footprint points must be[x,y]')
    for x in p:number(x,'footprint')
  poly=orient(Polygon(b['footprint'],b.get('holes',[])),sign=1)
  if poly.is_empty or not poly.is_valid or poly.area<=.01:raise ValueError(f'Invalid building footprint:{bid}')
  if b.get('material_id') not in mats:raise ValueError(f'Unknown material on{bid}')
  height=number(b.get('height_m'),'building height',.1,1000);base=number(b.get('base_z_m',0),'base z',-1000,10000)
  if not b.get('height_source'):raise ValueError(f'Height provenance required:{bid}')
  if source_city:
   ident(b.get('parent_id'))
   if b.get('vertical_geometry_revision')!=GEOMETRY_REVISION:raise ValueError('Missing corrected per-volume source semantics: '+bid)
   ground=number(b.get('ground_z_m'),'foundation reference',-1000,10000);bottom=number(b.get('bottom_above_ground_m'),'bottom above foundation',0,1000);roof=number(b.get('roof_above_ground_m'),'roof above foundation',0,1000)
   if roof<=bottom or abs(base-ground-bottom)>1e-5 or abs(height-(roof-bottom))>1e-5:raise ValueError('Inconsistent occupied source interval: '+bid)
   parts=b.get('source_parts')
   if not isinstance(parts,list) or not parts or any(not part.get('semantics') or len(part.get('normalized_interval_m',[]))!=2 for part in parts):raise ValueError('Source interval provenance missing: '+bid)
  buildings.append((b,poly,base,height))
 ground=city.get('ground')
 if ground:
  if ground.get('material_id') not in mats:raise ValueError('Ground material missing')
  number(ground.get('z_m',0),'ground z',-1000,10000)
 terrain=city.get('terrain')
 if terrain:
  if terrain.get('material_id') not in mats:raise ValueError('Terrain material must be explicitly specified')
  nx,ny=terrain.get('nx'),terrain.get('ny');heights=terrain.get('heights_m',[])
  if not isinstance(nx,int) or not isinstance(ny,int) or not 2<=nx<=257 or not 2<=ny<=257 or len(heights)!=ny or any(len(row)!=nx for row in heights):raise ValueError('Invalid terrain grid')
  for row in heights:
   for z in row:number(z,'terrain height',-1000,10000)
  if len(terrain.get('bounds',[]))!=4:raise ValueError('Terrain bounds missing')
 return mats,buildings

def ground_height(city,x,y):
 terrain=city.get('terrain')
 if not terrain:return city.get('ground',{}).get('z_m',0)
 x0,y0,x1,y1=terrain['bounds'];nx,ny=terrain['nx'],terrain['ny']
 if not x0<=x<=x1 or not y0<=y<=y1:raise ValueError('Device outside terrain bounds')
 u=(x-x0)/(x1-x0)*(nx-1);v=(y-y0)/(y1-y0)*(ny-1);i=min(nx-2,int(u));j=min(ny-2,int(v));fx,fy=u-i,v-j;h=terrain['heights_m']
 # Match the exported mesh diagonal a->c exactly; bilinear interpolation is not its surface.
 if fy<=fx:return (1-fx)*h[j][i]+(fx-fy)*h[j][i+1]+fy*h[j+1][i+1]
 return (1-fy)*h[j][i]+fx*h[j+1][i+1]+(fy-fx)*h[j+1][i]

def position_agl(city,x,y,height_agl_m):
 return [x,y,ground_height(city,x,y)+height_agl_m]

def probe_points(city,points):
 if not isinstance(points,list) or len(points)>256:raise ValueError('Probe input must have at most256 points')
 records=[];buildings=city.get('buildings',[]);polys=[Polygon(b['footprint'],b.get('holes',[])) for b in buildings];tree=shapely.STRtree(polys)
 for i,entry in enumerate(points):
  xy=entry.get('position_m',entry.get('xy_m',[])) if isinstance(entry,dict) else entry
  if not isinstance(xy,(list,tuple)) or len(xy)<2:raise ValueError('Probe points require [x,y] or position_m')
  x,y=[number(v,'probe coordinate',-10000,10000) for v in xy[:2]];point=Point(x,y);occupied=[]
  for index in tree.query(point,predicate='intersects'):
   b=buildings[int(index)];occupied.append({'id':b['id'],'base_z_m':b.get('base_z_m',0),'roof_z_m':b.get('base_z_m',0)+b['height_m']})
  records.append({'id':entry.get('id',str(i)) if isinstance(entry,dict) else str(i),'x_m':x,'y_m':y,'ground_z_m':ground_height(city,x,y),'buildings_at_point':occupied})
 return {'city_id':city['id'],'points':records,'note':'Read-only geometry probes. Device height/placement remains the worker choice; local z = ground_z_m + chosen AGL, unless a different physical support is intended.'}

def validate_config(cfg,buildings,city):
 ident(cfg.get('experiment_id'))
 if not cfg.get('hypothesis'):raise ValueError('Worker must state its hypothesis')
 number(cfg.get('frequency_hz'),'frequency',5e8,100e9)
 placement_errors=[]
 for key,limit in [('transmitters',8),('receivers',256)]:
  devices=cfg.get(key,[])
  if not 1<=len(devices)<=limit:raise ValueError(f'{key} count must be1..{limit}')
  seen=set()
  for d in devices:
   did=ident(d.get('id'))
   if did in seen:raise ValueError('Duplicate device identifier')
   seen.add(did);pos=d.get('position_m',[])
   if not isinstance(pos,(list,tuple)) or len(pos)!=3:raise ValueError(f'{key}:{did} position_m must be [x,y,z] in local meters')
   for x in pos:number(x,'device position',-10000,10000)
   if city.get('terrain') or city.get('ground'):
    ground_z=ground_height(city,pos[0],pos[1])
    if pos[2]<=ground_z+.01:placement_errors.append(f'{key}:{did} is on/below ground (device_z_m={pos[2]:.4f}, ground_z_m={ground_z:.4f})')
   for b,p,z,h in buildings:
    if z-1e-4<=pos[2]<=z+h+1e-4 and p.buffer(1e-4).covers(Point(pos[:2])):
     if key=='transmitters' or not cfg.get('allow_indoor_receivers',False):placement_errors.append(f'{key}:{did} is inside/on building:{b["id"]} (device_z_m={pos[2]:.4f}, base_z_m={z:.4f}, roof_z_m={z+h:.4f})')
   if key=='transmitters':number(d.get('power_dbm'),'transmit power',-60,70)
   if 'orientation_rad' in d:
    if not isinstance(d['orientation_rad'],(list,tuple)) or len(d['orientation_rad'])!=3:raise ValueError(f'{key}:{did} orientation_rad requires [yaw,pitch,roll] in radians, not a scalar')
    for x in d['orientation_rad']:number(x,'orientation',-100,100)
 if placement_errors:raise ValueError('Invalid device placements; no simulation was run. For all chosen coordinates in one bounded geometry query use --probe-points YOUR_CONFIG.json --output probes.json, then use its actual ground_z_m/occupied intervals; do not approximate terrain as flat. '+'; '.join(placement_errors[:24])+(f'; {len(placement_errors)-24} additional placement conflicts' if len(placement_errors)>24 else ''))
 visualization=cfg.get('visualization',{})
 if not isinstance(visualization,dict):raise ValueError('visualization must be an object')
 budget=visualization.get('max_paths_total',20000)
 if not isinstance(budget,int) or isinstance(budget,bool) or not 1<=budget<=20000:raise ValueError('visualization.max_paths_total must be an integer in[1,20000]')
 solver=cfg.get('solver',{})
 for key,lo,hi in [('max_depth',0,5),('samples_per_src',1,2000000),('max_num_paths_per_src',1,65536),('seed',0,2**31-1)]:
  v=solver.get(key)
  if not isinstance(v,int) or isinstance(v,bool) or not lo<=v<=hi:raise ValueError(f'solver.{key} must be integer in[{lo},{hi}]')
 for key in ['specular_reflection','refraction','diffraction']:
  if not isinstance(solver.get(key),bool):raise ValueError(f'solver.{key} must be boolean')
 for key in ['tx_pattern','rx_pattern']:
  if cfg.get(key,'iso') not in ['iso','dipole','tr38901']:raise ValueError('Unsupported antenna pattern')


def building_mesh(poly,base,height):
 vertices=[];faces=[];lookup={}
 def idx(p):
  p=tuple(map(float,p))
  if p not in lookup:lookup[p]=len(vertices);vertices.append(p)
  return lookup[p]
 for ring in [poly.exterior,*poly.interiors]:
  xy=list(ring.coords)
  for a,b in zip(xy,xy[1:]):
   aa=idx((*a,base));bb=idx((*b,base));cc=idx((*b,base+height));dd=idx((*a,base+height));faces.extend([(aa,bb,cc),(aa,cc,dd)])
 for tri in shapely.constrained_delaunay_triangles(poly).geoms:
  points=list(orient(tri,sign=1).exterior.coords)[:3];faces.append(tuple(idx((*p,base+height)) for p in points))
 return vertices,faces

def write_ply(path,verts,faces):
 # Binary mesh avoids expensive text parsing on every bounded CPU run.
 header=(f'ply\nformat binary_little_endian 1.0\nelement vertex {len(verts)}\nproperty float x\nproperty float y\nproperty float z\nelement face {len(faces)}\nproperty list uchar int vertex_indices\nend_header\n').encode()
 face_dtype=np.dtype([('count','u1'),('vertices','<i4',(3,))]);packed=np.empty(len(faces),dtype=face_dtype);packed['count']=3;packed['vertices']=np.asarray(faces,dtype='<i4')
 with open(path,'wb') as f:f.write(header);f.write(np.asarray(verts,dtype='<f4').tobytes());f.write(packed.tobytes())

def create_scene(city,cfg,temp,mats,buildings):
 # XML references generated, traversal-free local filenames; all materials explicit.
 import xml.etree.ElementTree as ET
 root=ET.Element('scene',version='3.0.0')
 for i,m in enumerate(mats.values()):
  node=ET.SubElement(root,'bsdf',type='itu-radio-material',id='mat'+str(i));ET.SubElement(node,'string',name='type',value=m['itu_type']);ET.SubElement(node,'float',name='thickness',value=str(m['thickness_m']))
 midx={mid:i for i,mid in enumerate(mats)};mesh_records=[]
 for i,(parent_id,material_id,vertices,faces) in enumerate(envelope_meshes(buildings)):
  mesh_records.append(('building'+str(i),vertices,faces,material_id))
 if city.get('terrain'):
  t=city['terrain'];x0,y0,x1,y1=t['bounds'];nx,ny=t['nx'],t['ny'];verts=[(x0+i*(x1-x0)/(nx-1),y0+j*(y1-y0)/(ny-1),t['heights_m'][j][i]) for j in range(ny) for i in range(nx)];faces=[]
  for j in range(ny-1):
   for i in range(nx-1):
    a=j*nx+i;faces.extend([(a,a+1,a+nx+1),(a,a+nx+1,a+nx)])
  mesh_records.append(('terrain',verts,faces,t['material_id']))
 elif city.get('ground'):
  g=city['ground'];x0,y0,x1,y1=city['bounds'];z=g.get('z_m',0);mesh_records.append(('ground',[(x0,y0,z),(x1,y0,z),(x1,y1,z),(x0,y1,z)],[(0,1,2),(0,2,3)],g['material_id']))
 # Explicit validation planes are supported only for the toolkit's analytic fixtures.
 for i,s in enumerate(city.get('validation_surfaces',[])):
  mesh_records.append(('fixture'+str(i),s['vertices_m'],s['faces'],s['material_id']))
 for name,verts,faces,mid in mesh_records:
  filename=name+'.ply';write_ply(temp/filename,verts,faces);shape=ET.SubElement(root,'shape',type='ply',id=name);ET.SubElement(shape,'string',name='filename',value=str(temp/filename));ET.SubElement(shape,'ref',id='mat'+str(midx[mid]))
 xmlpath=temp/'scene.xml';ET.ElementTree(root).write(xmlpath,encoding='unicode')
 scene=rt.load_scene(str(xmlpath),merge_shapes=True);scene.frequency=cfg['frequency_hz']
 scene.tx_array=rt.PlanarArray(num_rows=1,num_cols=1,vertical_spacing=.5,horizontal_spacing=.5,pattern=cfg.get('tx_pattern','iso'),polarization='V')
 scene.rx_array=rt.PlanarArray(num_rows=1,num_cols=1,vertical_spacing=.5,horizontal_spacing=.5,pattern=cfg.get('rx_pattern','iso'),polarization='V')
 for i,d in enumerate(cfg['transmitters']):scene.add(rt.Transmitter(name='tx'+str(i),position=d['position_m'],power_dbm=d['power_dbm'],orientation=d.get('orientation_rad',[0,0,0])))
 for i,d in enumerate(cfg['receivers']):scene.add(rt.Receiver(name='rx'+str(i),position=d['position_m'],orientation=d.get('orientation_rad',[0,0,0])))
 return scene,sum(len(x[2]) for x in mesh_records)

def db(v):return 10*math.log10(v) if v>0 else None

def _simulate_batch(city,cfg,quotas=None):
 begin=time.perf_counter();frequency=number(cfg.get('frequency_hz'),'frequency',5e8,100e9);mats,buildings=validate_city(city,frequency);validate_config(cfg,buildings,city)
 if mi.variant()!=BACKEND:raise RuntimeError('CPU backend invariant violated')
 dr.set_thread_count(min(4,max(1,int(os.environ.get('CITY_RADIO_THREADS','4')))))
 with tempfile.TemporaryDirectory(prefix='city-radio-') as temp:
  scene,nfaces=create_scene(city,cfg,pathlib.Path(temp),mats,buildings);buildtime=time.perf_counter()-begin
  settings=cfg['solver'];solver=rt.PathSolver(deterministic=True)
  candidate_diagnostics={};candidate_generator=solver._candidate_generator
  def measured_candidates(**kwargs):
   buffer=candidate_generator(**kwargs);buffer.schedule();dr.eval()
   stored=min(int(np.max(np.asarray(buffer.paths_counter))),buffer.buffer_size);sources=np.asarray(buffer.source_indices)[:stored];counts=[int(np.count_nonzero(sources==i)) for i in range(len(cfg['transmitters']))]
   capacity=kwargs['max_num_paths_per_src'];candidate_diagnostics.update({'method':'stored-candidate-slots-v2','candidate_capacity_per_transmitter':capacity,'generated_candidates':sum(counts),'per_transmitter':[{'tx_id':tx['id'],'candidate_count':count,'capacity_reached':count>=capacity} for tx,count in zip(cfg['transmitters'],counts)],'scope':'Candidates before image-method/field validation; capacity reached means search was truncated, even if few valid paths survive.'})
   return buffer
  solver._candidate_generator=measured_candidates
  paths=solver(scene,max_depth=settings['max_depth'],samples_per_src=settings['samples_per_src'],max_num_paths_per_src=settings['max_num_paths_per_src'],los=True,specular_reflection=settings['specular_reflection'],diffuse_reflection=False,refraction=settings['refraction'],diffraction=settings['diffraction'],edge_diffraction=settings.get('edge_diffraction',False),seed=settings['seed'],synthetic_array=True)
  ar,ai=(np.asarray(x) for x in paths.a);valid=np.asarray(paths.valid);tau=np.asarray(paths.tau);vertices=np.asarray(paths.vertices);interactions=np.asarray(paths.interactions)
  # One antenna per device; geometry arrays omit these singleton axes in synthetic mode.
  ar=ar[:,0,:,0,:];ai=ai[:,0,:,0,:]
  if valid.ndim==5:valid=valid[:,0,:,0,:];tau=tau[:,0,:,0,:]
  if vertices.ndim==7:vertices=vertices[:,:,0,:,0,:,:];interactions=interactions[:,:,0,:,0,:]
  if valid.shape!=ar.shape or tau.shape!=ar.shape:raise RuntimeError('Unexpected Sionna path tensor shape')
  receivers,visualization,depth_histogram,interaction_histogram=export_paths(cfg,ar,ai,valid,tau,vertices,interactions,quotas)
  txs=cfg['transmitters'];total_paths=visualization['computed_path_count']
  runtime=time.perf_counter()-begin
  assumptions=['Geometry-based high-frequency ray approximation; not a measured-city calibrated prediction.','Received power is the noncoherent sum of computed path powers; small-scale coherent fading is not represented.','One vertically polarized antenna element per device; configured antenna patterns are included.','Only exported outer shells, material slabs and supplied terrain are modeled. Interiors, vegetation, cars and weather are absent.','No diffuse scattering: surface roughness is not known. Enabled diffraction is the solver approximation, with the configured interaction-depth limit.','Animation of ray travel must be labeled slowed explanatory playback, not propagation time.']
  if any(m['provenance']=='assumed' for m in mats.values()):assumptions.append('One or more material types/thicknesses are assumed; compare sensitivity before drawing location-specific conclusions.')
  if city.get('terrain'):assumptions.append(city['terrain'].get('resolution_note','Terrain is a sampled height mesh, not a current survey.'))
  result={'schema_version':1,'tool_version':TOOL_VERSION,'city_id':city['id'],'geometry_revision':city.get('geometry_revision','analytic-fixture'),'scene_sha256':canonical_sha(city),'experiment_id':cfg['experiment_id'],'run_id':canonical_sha({'city':city,'config':cfg,'tool':TOOL_VERSION})[:24],'role':cfg.get('role'),'parent_run_id':cfg.get('parent_run_id'),'hypothesis':cfg['hypothesis'],'solver':{'name':'Sionna RT','version':rt.__version__,'backend':mi.variant(),**settings,'deterministic':True,'threads':min(4,max(1,int(os.environ.get('CITY_RADIO_THREADS','4')))),'runtime_s':runtime,'scene_build_s':buildtime,'triangles':nfaces,'path_count':total_paths,'candidate_generation':candidate_diagnostics,'path_depth_histogram':depth_histogram,'interaction_histogram':interaction_histogram,'geometry_method':'per-parent occupied z-slab union; only external material surfaces; raised undersides and air gaps preserved','geometry_version':2},'frequency_hz':frequency,'transmitters':txs,'receivers':receivers,'visualization':visualization,'assumptions':assumptions,'input_hashes':{'city_canonical_sha256':canonical_sha(city),'config_canonical_sha256':canonical_sha(cfg)},'calibration':{'status':'not_site_calibrated','measurements_supplied':False}}
  return result

def simulate(city,cfg):
 # Bound Sionna target work without changing physical sites or their ray budget.
 # A deterministic sample lattice/seed is reused for each receiver batch.
 begin=time.perf_counter();mats,buildings=validate_city(city,number(cfg.get('frequency_hz'),'frequency',5e8,100e9));validate_config(cfg,buildings,city)
 nr=len(cfg['receivers']);settings=cfg['solver'];nt=len(cfg['transmitters'])
 requested=settings.get('receiver_batch_size',8)
 if not isinstance(requested,int) or isinstance(requested,bool) or not 1<=requested<=16:raise ValueError('solver.receiver_batch_size must be an integer in[1,16]')
 chunk=min(requested,max(1,2000000//max(1,settings['samples_per_src']*nt*max(1,settings['max_depth']))))
 if nr<=chunk:return _simulate_batch(city,cfg)
 budget=cfg.get('visualization',{}).get('max_paths_total',20000);quotas=[budget//nr+(i<budget%nr) for i in range(nr)]
 merged=None;batch_records=[]
 for start in range(0,nr,chunk):
  part=copy.deepcopy(cfg);part['receivers']=cfg['receivers'][start:start+chunk]
  r=_simulate_batch(city,part,quotas[start:start+chunk]);batch_records.append({'receiver_start':start,'receiver_count':len(part['receivers']),'runtime_s':r['solver']['runtime_s'],'computed_paths':r['solver']['path_count'],'candidate_generation':r['solver']['candidate_generation']})
  if merged is None:merged=r
  else:
   merged['receivers'].extend(r['receivers']);merged['solver']['path_count']+=r['solver']['path_count'];merged['solver']['scene_build_s']+=r['solver']['scene_build_s']
   for key in ['path_depth_histogram','interaction_histogram']:
    for name,count in r['solver'][key].items():merged['solver'][key][name]=merged['solver'][key].get(name,0)+count
  del r;gc.collect();dr.flush_malloc_cache()
 merged['run_id']=canonical_sha({'city':city,'config':cfg,'tool':TOOL_VERSION})[:24];merged['input_hashes']['config_canonical_sha256']=canonical_sha(cfg)
 merged['solver']['candidate_generation']={'method':'stored-candidate-slots-v2','batches':len(batch_records),'generated_candidates':sum(x['candidate_generation']['generated_candidates'] for x in batch_records),'capacity_reached_batches':sum(any(t['capacity_reached'] for t in x['candidate_generation']['per_transmitter']) for x in batch_records),'scope':'See each receiver_batches entry for per-transmitter candidate capacity; all counts precede field validation.'};merged['solver']['runtime_s']=time.perf_counter()-begin;merged['solver']['receiver_batches']=batch_records;merged['solver']['receiver_batch_size_effective']=chunk
 computed=merged['solver']['path_count'];exported=sum(len(rx['paths']) for rx in merged['receivers'])
 merged['visualization']={'computed_path_count':computed,'exported_path_count':exported,'max_paths_total':budget,'is_subset':exported<computed,'selection_method':'Fixed fair per-receiver quotas across CPU batches; strongest received-power paths within each quota; transmitter/path-index tie order. Unused quotas are not reassigned.','aggregate_power_scope':'All valid finite positive computed paths per receiver batch; display selection never changes link powers or counts.'}
 merged['assumptions'].append('Receiver batches use the same transmitter sampling/seed; each batch has its own max_num_paths_per_src candidate cap. Check sampling and candidate-cap convergence before conclusions.')
 return merged

def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--city',required=True,type=pathlib.Path);p.add_argument('--config',type=pathlib.Path);p.add_argument('--output',type=pathlib.Path,default=pathlib.Path('result.json'));p.add_argument('--inspect',action='store_true');p.add_argument('--probe-points',type=pathlib.Path);p.add_argument('--height-at',nargs=2,type=float,metavar=('X','Y'));a=p.parse_args();city=json.loads(a.city.read_text())
 if a.probe_points:
  query=json.loads(a.probe_points.read_text());points=query.get('points',query.get('receivers',[])) if isinstance(query,dict) else query;probes=probe_points(city,points);probes['city_file_sha256']=hashlib.sha256(a.city.read_bytes()).hexdigest();a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_text(json.dumps(probes,indent=2)+'\n');print(json.dumps({'output':str(a.output),'point_count':len(probes['points']),'scope':'Read-only terrain/occupancy facts; no simulation and no chosen device placements.'}));return
 if a.inspect:
  print(json.dumps({'city_id':city['id'],'geometry_revision':city.get('geometry_revision'),'required_source_geometry_revision':GEOMETRY_REVISION,'units':city['units'],'bounds':city['bounds'],'origin':city.get('origin'),'buildings':len(city.get('buildings',[])),'terrain':{k:v for k,v in city.get('terrain',{}).items() if k!='heights_m'},'materials':city['materials'],'quality':city.get('quality'),'assumptions':city.get('assumptions')}));return
 if a.height_at:
  x,y=a.height_at;occupied=[]
  for b in city.get('buildings',[]):
   if Polygon(b['footprint'],b.get('holes',[])).covers(Point(x,y)):occupied.append({'id':b['id'],'base_z_m':b.get('base_z_m',0),'roof_z_m':b.get('base_z_m',0)+b['height_m'],'height_source':b.get('height_source')})
  print(json.dumps({'x_m':x,'y_m':y,'ground_z_m':ground_height(city,x,y),'ground_interpolation':'piecewise triangles, diagonal lower-left to upper-right','buildings_at_point':occupied,'note':'Device z is a coordinate relative to the scene origin elevation reference, not AGL or geodetic elevation. Add your selected clearance to the reported local ground or roof coordinate.'}));return
 if not a.config:p.error('--config is required for a simulation')
 import fcntl
 lockpath=pathlib.Path(os.environ.get('CITY_RADIO_LOCK','/state/city-radio-runtime/run.lock'));lockpath.parent.mkdir(parents=True,exist_ok=True);lock=lockpath.open('a')
 try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
 except BlockingIOError:raise SystemExit('A city-radio run is already active for this worker; inspect that run before starting another.')
 cfg=json.loads(a.config.read_text());result=simulate(city,cfg);result['input_hashes']['city_file_sha256']=hashlib.sha256(a.city.read_bytes()).hexdigest();result['input_hashes']['config_file_sha256']=hashlib.sha256(a.config.read_bytes()).hexdigest();result['input_hashes']['tool_source_sha256']=hashlib.sha256(pathlib.Path(__file__).read_bytes()).hexdigest();result['input_hashes']['tool_modules_sha256']={name:hashlib.sha256(pathlib.Path(__file__).with_name(name).read_bytes()).hexdigest() for name in ['city_radio.py','mesh_envelope.py','path_export.py']};a.output.parent.mkdir(parents=True,exist_ok=True);temp=a.output.with_suffix(a.output.suffix+'.tmp');temp.write_text(json.dumps(result,separators=(',',':'),allow_nan=False)+'\n');temp.replace(a.output);print(json.dumps({'output':str(a.output),'run_id':result['run_id'],'runtime_s':result['solver']['runtime_s'],'paths':result['solver']['path_count'],'backend':result['solver']['backend'],'candidate_generation':result['solver'].get('candidate_generation'),'exported_paths':result['visualization']['exported_path_count']}))
if __name__=='__main__':main()
