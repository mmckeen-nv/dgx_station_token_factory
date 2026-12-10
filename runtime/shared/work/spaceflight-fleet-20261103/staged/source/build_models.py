"""Metre-scale concept geometry generated from each spacecraft's specification."""
from pathlib import Path
import json,math,hashlib
import numpy as np
import trimesh
R=Path(__file__).resolve().parent.parent

def make(c):
 scene=trimesh.Scene();w,h,d=c['bus_dimensions_m'];gold=[182,153,84,255];blue=[20,57,104,255];silver=[153,170,178,255];dark=[28,36,42,255]
 def add(mesh,name,color,position=(0,0,0)):
  mesh.visual.vertex_colors=color;mesh.apply_translation(position);scene.add_geometry(mesh,node_name=name,geom_name=name)
 def box(name,extent,pos,col):add(trimesh.creation.box(extents=extent),name,col,pos)
 box('insulated_bus',[w,h,d],[0,0,0],gold)
 for z in [-d*.51,d*.51]:box('radiator_'+str(z),[w*.85,h*.65,.025],[0,0,z],silver)
 area=c['power']['solar_area_m2'];side=c['model']['sail_side_m']
 if area:
  length=math.sqrt(area/2)*1.4;width=(area/2)/length
  for sign in [-1,1]:
   x=sign*(w/2+length/2+.3);box('solar_panel_'+str(sign),[length,width,.035],[x,0,0],blue);box('panel_support_'+str(sign),[.6,.08,.08],[sign*(w/2+.25),0,0],silver)
   for j in range(12):box('cell_grid_'+str(sign)+'_'+str(j),[.012,width,.006],[x-length/2+j*length/12,0,.021],[65,97,130,255])
 if side:
  for sign in [-1,1]:
   box('sail_boom_'+str(sign),[side*1.414,.035,.035],[0,0,-d],silver);scene.geometry['sail_boom_'+str(sign)].apply_transform(trimesh.transformations.rotation_matrix(sign*math.pi/4,[0,0,1],point=[0,0,-d]))
  # Four separate reflective quadrants and deployment seams, in real metres.
  corners=[[-side/2,-side/2,-d], [side/2,-side/2,-d], [side/2,side/2,-d], [-side/2,side/2,-d]]
  for k in range(4):
   mesh=trimesh.Trimesh(vertices=[[0,0,-d+.003],corners[k],corners[(k+1)%4]],faces=[[0,1,2],[2,1,0]],process=False)
   add(mesh,'sail_quadrant_'+str(k),[[173,181,201,255],[132,145,166,255],[187,188,202,255],[148,163,182,255]][k])
  for k in range(1,12):
   box('sail_fold_x_'+str(k),[side,.015,.006],[0,-side/2+side*k/12,-d+.009],[110,124,145,255])
   box('sail_fold_y_'+str(k),[.015,side,.006],[-side/2+side*k/12,0,-d+.009],[110,124,145,255])
 dish=c['communications']['high_gain_dish_m'];verts=[];faces=[];rings=12;steps=48
 for j in range(rings+1):
  r=dish/2*j/rings
  for k in range(steps):
   th=k/steps*2*math.pi;verts.append([r*math.cos(th),r*math.sin(th),r*r/max(dish,1e-6)+d*.8])
 for j in range(rings):
  for k in range(steps):a=j*steps+k;b=j*steps+(k+1)%steps;faces.extend([[a,b,a+steps],[b,b+steps,a+steps]])
 add(trimesh.Trimesh(vertices=verts,faces=faces,process=True),'high_gain_paraboloid',[205,212,216,255]);box('antenna_mount',[.12,.12,d*.5],[0,0,d*.55],silver)
 add(trimesh.creation.cone(radius=max(.07,w*.18),height=h*.4,sections=32),'main_thruster',dark,[0,-h*.6,-d*.5])
 boom=c['model']['boom_length_m'];box('science_boom',[boom,.035,.035],[w/2+boom/2,0,d*.3],silver);box('science_sensor',[.18,.18,.16],[w/2+boom,0,d*.3],dark)
 if c['power']['radioisotope_W']:
  for x in [-w*.7,w*.7]:
   add(trimesh.creation.cylinder(radius=w*.16,height=h*.6,sections=24),'RTG_'+str(x),dark,[x,-h*.4,0])
   for z in np.linspace(-h*.3,h*.3,7):add(trimesh.creation.cylinder(radius=w*.22,height=.025,sections=24),'RTG_fin_'+str(x)+'_'+str(z),silver,[x,-h*.4,z])
 for i in range(3):box('instrument_'+str(i),[w*.2,h*.15,.12],[(i-1)*w*.3,h*.3,d*.56],dark)
 return scene
def build():
 reports=[]
 for c in json.loads((R/'data/fleet-specifications.json').read_text()):
  scene=make(c);p=R/'models'/(c['id']+'.glb');p.write_bytes(scene.export(file_type='glb'));(R/'models'/(c['id']+'.obj')).write_text(scene.export(file_type='obj'))
  bounds=scene.bounds;assert np.isfinite(bounds).all() and len(scene.geometry)>5
  reports.append({'id':c['id'],'geometry_parts':len(scene.geometry),'bounds_m':bounds.tolist(),'glb_sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'units':'metres','type':'parametric concept model, not flight-qualified CAD'})
 (R/'MODEL-VALIDATION.json').write_text(json.dumps({'passed':True,'models':reports},indent=2));print('Exported',len(reports),'GLB and OBJ spacecraft models')

if __name__=="__main__":build()
