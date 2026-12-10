"""Reproducible concept tooling CAD; no production or road-safety qualification."""
import sys,math,json,hashlib,base64,struct
from pathlib import Path
R=Path(__file__).resolve().parents[1];sys.path.append(str(R/'worker-kit'))
from extract_native import tessellate
from OCP.gp import gp_Pnt,gp_Vec,gp_Ax2,gp_Dir,gp_Trsf,gp_Ax1
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox,BRepPrimAPI_MakeCylinder,BRepPrimAPI_MakePrism
from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakePolygon,BRepBuilderAPI_MakeFace,BRepBuilderAPI_Transform
from OCP.BRepOffsetAPI import BRepOffsetAPI_ThruSections
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.STEPControl import STEPControl_Writer,STEPControl_AsIs
from OCP.IFSelect import IFSelect_RetDone
from OCP.TopoDS import TopoDS_Compound
from OCP.BRep import BRep_Builder
OUT=R/'data/manufacturing';OUT.mkdir(parents=True,exist_ok=True)
def box(x,y,z,w,d,h):return BRepPrimAPI_MakeBox(gp_Pnt(x,y,z),w,d,h).Shape()
def wire(points):
 p=BRepBuilderAPI_MakePolygon()
 for x,y,z in points:p.Add(gp_Pnt(x,y,z))
 p.Close();return p.Wire()
def loft(sections):
 l=BRepOffsetAPI_ThruSections(True,False)
 for pts in sections:l.AddWire(wire(pts))
 l.Build();return l.Shape()
def rect(w,d,z):
 r=7;points=[]
 for cx,cy,start in [(w/2-r,d/2-r,0),(-w/2+r,d/2-r,90),(-w/2+r,-d/2+r,180),(w/2-r,-d/2+r,270)]:
  for i in range(9):
   a=math.radians(start+i*90/8);points.append((cx+r*math.cos(a),cy+r*math.sin(a),z))
 return points
def cut(a,b):return BRepAlgoAPI_Cut(a,b).Shape()
def ring(ro,ri,w):return cut(BRepPrimAPI_MakeCylinder(ro,w).Shape(),BRepPrimAPI_MakeCylinder(ri,w).Shape())
def translate(s,x,y,z):
 t=gp_Trsf();t.SetTranslation(gp_Vec(x,y,z));return BRepBuilderAPI_Transform(s,t,True).Shape()
def save(id,name,parts,parameters,limits):
 compound=TopoDS_Compound();bb=BRep_Builder();bb.MakeCompound(compound);rows=[]
 for i,(label,role,shape) in enumerate(parts):
  valid=BRepCheck_Analyzer(shape).IsValid()
  if not valid:raise ValueError(label+' invalid topology')
  bb.Add(compound,shape);v=tessellate(shape,.3);m=dict(positions=base64.b64encode(struct.pack('<%sf'%len(v),*v)).decode(),triangles=len(v)//9,lower=[min(v[a::3]) for a in range(3)],upper=[max(v[a::3]) for a in range(3)]);m.update(id=f'{id}-{i}',name=label,role=role,level=i,valid_solid_topology=valid);rows.append(m)
 writer=STEPControl_Writer();writer.Transfer(compound,STEPControl_AsIs);path=OUT/(id+'.step')
 if writer.Write(str(path))!=IFSelect_RetDone:raise ValueError('STEP export failed')
 return dict(id=id,name=name,units='mm',state='Generated concept CAD · not manufacturing qualified',components=rows,parameters=parameters,source_file=path.name,native_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),limitations=limits)
def build():
 outer=loft([rect(76,156,0),rect(77.2,157.2,12)]);inner=loft([rect(72,152,1.8),rect(73.2,153.2,13)]);part=cut(outer,inner)
 # Separate cavity and core are shown in an exploded presentation, not a closed production tool.
 cavity=cut(box(-60,-100,-12,120,200,24),outer);core=loft([rect(72,152,1.8),rect(73.1,153.1,12)])
 parts=[('Phone case · drafted shell','part',translate(part,0,0,35)),('Cavity insert','tool',cavity),('Core insert','core',translate(core,0,0,70))]
 for x in [-48,48]:
  for y in [-88,88]:parts.append(('Guide pin','pin',translate(BRepPrimAPI_MakeCylinder(4,25).Shape(),x,y,12)))
 phone=save('phone-mold','Phone case · injection tooling',parts,{'wall_mm':2,'floor_mm':1.8,'draw_depth_mm':12,'outer_draft_degrees':math.degrees(math.atan(.6/12)),'assembly_display':'Exploded along draw axis; source exports preserve these presentation offsets'},['Actual drafted shell and boolean-cut cavity; gate/runner, ejectors, shrinkage compensation, cooling and fill/pack/warp simulation remain to be designed.','No moldflow or tooling acceptance is claimed.'])
 from automotive_door import build_door
 stamp,door_meta,checks=build_door(dict(box=box,wire=wire,loft=loft,cut=cut,translate=translate,save=save))
 for component,metadata in zip(stamp['components'],door_meta):component.update(metadata)
 # Export separate assembled product and matched tool candidates; the product STEP
 # must not open as a giant block enclosing the door.
 from OCP.STEPControl import STEPControl_Reader
 reader=STEPControl_Reader();reader.ReadFile(str(OUT/'door-stamp.step'));reader.TransferRoots()
 from OCP.TopoDS import TopoDS_Iterator
 it=TopoDS_Iterator(reader.OneShape());native=[]
 while it.More():native.append(it.Value());it.Next()
 if len(native)!=len(door_meta):raise ValueError('STEP component roundtrip mismatch')
 for group,filename in [('product','door-assembly.step'),('tooling','door-draw-tools.step')]:
  comp=TopoDS_Compound();builder=BRep_Builder();builder.MakeCompound(comp)
  for shape,metadata in zip(native,door_meta):
   if metadata['group']==group:builder.Add(comp,shape)
  writer=STEPControl_Writer();writer.Transfer(comp,STEPControl_AsIs)
  if writer.Write(str(OUT/filename))!=IFSelect_RetDone:raise ValueError('Separate STEP export failed')
 stamp['source_file']='door-assembly.step';stamp['native_sha256']=hashlib.sha256((OUT/'door-assembly.step').read_bytes()).hexdigest()
 stamp['additional_files']=['door-draw-tools.step','door-engineering-checks.json']

 stamp['packaging_checks']=checks
 stamp['product_mass_kg']=round(sum(c['mass_kg'] for c in stamp['components'] if c['group']=='product'),3)
 (OUT/'door-engineering-checks.json').write_text(json.dumps({'state':'CAD concept checks only','all_topology_valid':all(c['valid_solid_topology'] for c in stamp['components']),'component_count':len(stamp['components']),'product_mass_kg':stamp['product_mass_kg'],'selected_packaging_checks':checks,'exhaustive_clash_check':False,'forming_simulation':False,'bom':[{k:v for k,v in c.items() if k not in ['positions']} for c in stamp['components']]},indent=2))
 parts=[('Wheel rim','core',ring(125,100,205)),('Compliant outer band','part',ring(295,262,205))]
 for i in range(48):
  a=2*math.pi*i/48;pts=[]
  for side,rs in [(1,range(125,263,8)),(-1,range(261,124,-8))]:
   for rr in rs:
    angle=a+.12*math.sin((rr-125)/137*math.pi)+side*.012;pts.append((rr*math.cos(angle),rr*math.sin(angle),0))
  face=BRepBuilderAPI_MakeFace(wire(pts)).Face();parts.append((f'Compliant spoke {i+1:02}','spoke',BRepPrimAPI_MakePrism(face,gp_Vec(0,0,205)).Shape()))
 for i in range(72):
  a=i*2*math.pi/72
  for band in range(3):
   pts=[(rr*math.cos(t),rr*math.sin(t),band*69) for rr,t in [(294,a+.008),(309,a+.008),(309,a+.068),(294,a+.068)]];face=BRepBuilderAPI_MakeFace(wire(pts)).Face();parts.append((f'Tread block {i:02}-{band}','tread',BRepPrimAPI_MakePrism(face,gp_Vec(0,0,64)).Shape()))
 tire=save('airless-tire','Airless wheel · winter tread concept',parts,{'outer_diameter_mm':618,'width_mm':205,'spokes':48,'tread_blocks':216,'load_case_N':4000,'qualification':'No inflation; no proven snow/ice performance'},['Real annular bands, curved solid spokes and separated tread blocks. These are design candidates, not validated tires.','Snow/ice traction, viscoelastic nonlinear FEA, fatigue, heat buildup, contact pressure, drainage and road testing remain required. No safety or adverse-weather performance claim.'])
 (OUT/'projects.json').write_text(json.dumps([phone,stamp,tire],separators=(',',':')));print('MANUFACTURING_CAD_COMPLETE')
if __name__=='__main__':build()
