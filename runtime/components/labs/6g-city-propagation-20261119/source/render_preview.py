#!/usr/bin/env python3
"""CPU optical preview of exact saved city/ray results. No RF experiment is run."""
import argparse,hashlib,json,math,os,pathlib,tempfile,time
from city_radio import write_ply,validate_city,number,dr,mi,np,TOOL_VERSION
from mesh_envelope import envelope_meshes
from PIL import Image,ImageDraw,ImageFont
mi.set_variant('llvm_ad_rgb')
dr.set_thread_count(4)
COLORS={'concrete':[.32,.47,.53],'brick':[.51,.38,.31],'metal':[.55,.62,.65],'glass':[.23,.46,.53],'wood':[.46,.39,.28],'plasterboard':[.48,.49,.45]}
RAYS={'direct':[.20,.85,.92],'reflection':[1,.65,.18],'refraction':[1,.35,.62],'diffraction':[.65,.45,1]}
def sha(p):return hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest()
def diffuse(color):return {'type':'diffuse','reflectance':{'type':'rgb','value':color}}
def scene_geometry(city,temp,frequency):
 groups={}
 for parent,material,v,f in envelope_meshes(validate_city(city,frequency)[1]):
  verts,faces=groups.setdefault(material,([],[]));n=len(verts);verts.extend(v);faces.extend(tuple(i+n for i in face) for face in f)
 t=city.get('terrain');g=city.get('ground')
 if t:
  x0,y0,x1,y1=t['bounds'];nx,ny=t['nx'],t['ny'];v=[(x0+i*(x1-x0)/(nx-1),y0+j*(y1-y0)/(ny-1),t['heights_m'][j][i]) for j in range(ny) for i in range(nx)];f=[]
  for j in range(ny-1):
   for i in range(nx-1):
    a=j*nx+i;f.extend([(a,a+1,a+nx+1),(a,a+nx+1,a+nx)])
  groups['terrain']=(v,f)
 elif g:
  x0,y0,x1,y1=city['bounds'];z=g.get('z_m',0);groups['terrain']=([(x0,y0,z),(x1,y0,z),(x1,y1,z),(x0,y1,z)],[(0,1,2),(0,2,3)])
 shapes={}
 for n,(mid,(v,f)) in enumerate(groups.items()):
  p=temp/('mesh'+str(n)+'.ply');write_ply(p,v,f);shapes['surface'+str(n)]={'type':'ply','filename':str(p),'bsdf':diffuse([.11,.20,.23] if mid=='terrain' else COLORS.get(mid,[.35,.48,.51]))}
 return shapes

def power_color(v):
 if v is None:return [.3,.35,.4]
 t=max(0,min(1,(v+120)/70));stops=[[.25,.28,.46],[.22,.50,.75],[.30,.76,.73],[.75,.90,.42]];i=min(2,int(t*3));f=t*3-i
 return [a*(1-f)+b*f for a,b in zip(stops[i],stops[i+1])]

def optical(city,result,shapes,camera,target,width,height,spp,receiver,temp):
 data={'type':'scene','integrator':{'type':'path','max_depth':4},'ambient':{'type':'constant','radiance':{'type':'rgb','value':[.28,.35,.42]}},'sun':{'type':'directional','to_world':mi.ScalarTransform4f.look_at(origin=[-900,-700,1500],target=[0,0,0],up=[0,0,1]),'irradiance':{'type':'rgb','value':[3.2,3.0,2.6]}},'sensor':{'type':'perspective','fov':42,'fov_axis':'y','to_world':mi.ScalarTransform4f.look_at(origin=camera,target=target,up=[0,0,1]),'sampler':{'type':'independent','sample_count':spp},'film':{'type':'hdrfilm','width':width,'height':height,'pixel_format':'rgb','rfilter':{'type':'tent'}}},**shapes}
 extent=max(city['bounds'][2]-city['bounds'][0],city['bounds'][3]-city['bounds'][1]);marker=max(.6,extent/240);radius=max(.18,extent/900)
 for n,tx in enumerate(result.get('transmitters',[])):
  data['tx'+str(n)]={'type':'sphere','center':tx['position_m'],'radius':marker*1.6,'bsdf':diffuse([.75,1,.35])}
 for n,rx in enumerate(result.get('receivers',[])):
  data['rx'+str(n)]={'type':'sphere','center':rx['position_m'],'radius':marker,'bsdf':diffuse(power_color(rx.get('received_power_dbm')))}
 candidates=[r for r in result.get('receivers',[]) if r['id']==receiver] if receiver else result.get('receivers',[])[:1]
 if receiver and not candidates:raise ValueError('Requested receiver is absent from this result: '+receiver)
 shown=[];tubes={}
 for rx in candidates:
  for n,ray in enumerate(sorted(rx.get('paths',[]),key=lambda p:p['power_gain_linear'],reverse=True)[:12]):
   kinds=ray['interaction_types'];kind='refraction' if 'refraction' in kinds else 'diffraction' if 'diffraction' in kinds else 'reflection' if kinds else 'direct';shown.append({'receiver':rx['id'],'path_rank':n+1,'interaction_types':kinds})
   for j,(a,b) in enumerate(zip(ray['vertices_m'],ray['vertices_m'][1:])):
    if math.dist(a,b)<=.001:continue
    av=np.array(a,dtype=float);bv=np.array(b,dtype=float);axis=(bv-av)/math.dist(a,b);ref=np.array([0.,0.,1.] if abs(axis[2])<.9 else [0.,1.,0.]);u=np.cross(axis,ref);u/=np.linalg.norm(u);v=np.cross(axis,u);verts,faces=tubes.setdefault(kind,([],[]));offset=len(verts)
    for point in [av,bv]:
     for side in range(8):
      angle=side*math.pi/4;verts.append((point+radius*(math.cos(angle)*u+math.sin(angle)*v)).tolist())
    for side in range(8):
     nxt=(side+1)%8;faces.extend([(offset+side,offset+nxt,offset+8+nxt),(offset+side,offset+8+nxt,offset+8+side)])
 for kind,(verts,faces) in tubes.items():
  file=temp/('rays-'+kind+'.ply');write_ply(file,verts,faces);data['rays-'+kind]={'type':'ply','filename':str(file),'bsdf':diffuse(RAYS[kind])}
 image=mi.render(mi.load_dict(data),spp=spp,seed=91);rgb=np.array(mi.Bitmap(image).convert(mi.Bitmap.PixelFormat.RGB,mi.Struct.Type.UInt8,True));return Image.fromarray(rgb),shown

def main():
 parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--city',required=True,type=pathlib.Path);parser.add_argument('--baseline',required=True,type=pathlib.Path);parser.add_argument('--candidate',type=pathlib.Path);parser.add_argument('--output',required=True,type=pathlib.Path);parser.add_argument('--receiver');parser.add_argument('--camera',nargs=3,type=float);parser.add_argument('--look-at',nargs=3,type=float);parser.add_argument('--width',type=int,default=1280);parser.add_argument('--height',type=int,default=720);parser.add_argument('--samples',type=int,default=16);a=parser.parse_args()
 if not 400<=a.width<=1600 or not 300<=a.height<=1000 or not 1<=a.samples<=32:parser.error('CPU limits: width400..1600, height300..1000, samples1..32')
 if bool(a.camera)!=bool(a.look_at):parser.error('Supply --camera and --look-at together')
 if any(not math.isfinite(v) for v in [*(a.camera or []),*(a.look_at or [])]):parser.error('Camera coordinates must be finite')
 import fcntl
 lock=open('/state/city-radio-runtime/run.lock','a')
 try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
 except BlockingIOError:raise SystemExit('A CPU radio task is active; wait for it to finish before rendering.')
 started=time.perf_counter();city=json.loads(a.city.read_text());paths=[a.baseline]+([a.candidate] if a.candidate else []);results=[json.loads(p.read_text()) for p in paths];cityhash=sha(a.city)
 for result in results:
  if result.get('city_id')!=city['id'] or result.get('input_hashes',{}).get('city_file_sha256')!=cityhash:raise ValueError('Saved result does not match exact city input')
  if result.get('solver',{}).get('geometry_version')!=2:raise ValueError('Saved result used a deprecated mesh interpretation. Keep it as historical evidence; render current data only after a genuine corrected-source run.')
  if len(result.get('receivers',[]))>256 or len(result.get('transmitters',[]))>8:raise ValueError('Result count exceeds bounds')
  for rx in result['receivers']:
   for p in rx['paths']:
    if len(p['vertices_m'])>8 or any(len(v)!=3 or any(not math.isfinite(x) for x in v) for v in p['vertices_m']):raise ValueError('Invalid saved ray coordinates')
 x0,y0,x1,y1=city['scene_extent_m'] if 'scene_extent_m' in city else city['bounds'];span=max(x1-x0,y1-y0);zmin=min(z for row in city.get('terrain',{}).get('heights_m',[[0]]) for z in row);zmax=max(b.get('base_z_m',0)+b['height_m'] for b in city['buildings']);target=a.look_at or [(x0+x1)/2,(y0+y1)/2,(zmin+zmax)/2];camera=a.camera
 panels=len(results);panelw=(a.width-36-(panels-1)*12)//panels;panelh=a.height-132
 if camera is None:
  direction=np.array([.7,-.95,.85]);direction/=np.linalg.norm(direction);right=np.cross(direction,[0.,0.,1.]);right/=np.linalg.norm(right);up=np.cross(right,direction);tan_y=math.tan(math.radians(21));tan_x=tan_y*panelw/panelh
  points=[]
  for building in city['buildings']:
   for ring in [building['footprint'],*building.get('holes',[])]:
    for x,y in ring:
     points.extend([[x,y,building.get('base_z_m',0)],[x,y,building.get('base_z_m',0)+building['height_m']]])
  terrain=city.get('terrain')
  if terrain:
   xa,ya,xb,yb=terrain['bounds']
   points.extend([[xa+i*(xb-xa)/(terrain['nx']-1),ya+j*(yb-ya)/(terrain['ny']-1),z] for j,row in enumerate(terrain['heights_m']) for i,z in enumerate(row)])
  for result in results:
   points.extend(p['position_m'] for p in [*result['receivers'],*result['transmitters']])
  values=np.array(points);target=np.array(target);deltas=values-target
  target=target+right*(np.min(deltas@right)+np.max(deltas@right))/2+up*(np.min(deltas@up)+np.max(deltas@up))/2;deltas=values-target
  distance=float(np.max(deltas@direction+1.08*np.maximum(np.abs(deltas@right)/tan_x,np.abs(deltas@up)/tan_y)))
  camera=(target+direction*distance).tolist();target=target.tolist()
 image=Image.new('RGB',(a.width,a.height),'#0c1b25');draw=ImageDraw.Draw(image);font=ImageFont.load_default(size=17);small=ImageFont.load_default(size=12);title=ImageFont.load_default(size=23)
 draw.text((18,15),city.get('name',city['id'])+' / Urban Radio Lab',font=title,fill='#e0f1ec');draw.text((18,47),'CPU geometry preview / actual saved paths / materials are representative assumptions',font=small,fill='#97b4bd')
 records=[]
 with tempfile.TemporaryDirectory(prefix='city-radio-optical-') as temp:
  shapes=scene_geometry(city,pathlib.Path(temp),results[0]['frequency_hz'])
  for i,result in enumerate(results):
   rendered,shown=optical(city,result,shapes,camera,target,panelw,panelh,a.samples,a.receiver,pathlib.Path(temp));x=18+i*(panelw+12);image.paste(rendered,(x,91));label=('Baseline' if i==0 else 'Candidate')+' / '+str(len(result['receivers']))+' receivers / '+str(result['solver']['path_count'])+' computed paths';draw.text((x,70),label,font=font,fill='#b4e978' if i else '#6cdaeb');records.append({'file':str(paths[i]),'sha256':sha(paths[i]),'run_id':result['run_id'],'shown_rays':shown})
 draw.text((18,a.height-28),'Ray widths and device markers are enlarged for legibility. This is not an HTML screenshot or field calibration.',font=small,fill='#97b4bd');a.output.parent.mkdir(parents=True,exist_ok=True);image.save(a.output)
 receipt={'renderer':'Mitsuba CPU optical scene renderer','tool_version':TOOL_VERSION,'geometry_revision':city.get('geometry_revision'),'backend':mi.variant(),'threads':4,'samples':a.samples,'resolution':[a.width,a.height],'camera_local_m':camera,'look_at_local_m':target,'city_sha256':cityhash,'source_results':records,'png_sha256':sha(a.output),'runtime_s':time.perf_counter()-started,'scope':'Visualization of saved geometry and rays only; no RF experiment, no deployment design, no claim of worker authorship for toolkit'};a.output.with_suffix('.render.json').write_text(json.dumps(receipt,indent=2)+'\n');print(json.dumps({'png':str(a.output),'receipt':str(a.output.with_suffix('.render.json')),'runtime_s':receipt['runtime_s']}))
if __name__=='__main__':main()
