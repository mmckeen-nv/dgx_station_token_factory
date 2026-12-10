"""Read owned FCStd snapshots; tessellate saved BREP components without executing macros."""
from pathlib import Path
import base64,struct,json,hashlib,zipfile,xml.etree.ElementTree as ET,io,re,math
from OCP.TopoDS import TopoDS_Shape,TopoDS
from OCP.BRep import BRep_Builder,BRep_Tool
from OCP.BRepTools import BRepTools
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.TopExp import TopExp_Explorer
from OCP.TopAbs import TopAbs_FACE,TopAbs_REVERSED
from OCP.TopLoc import TopLoc_Location
from OCP.Bnd import Bnd_Box
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepCheck import BRepCheck_Analyzer
R=Path(__file__).resolve().parents[1];E=R.parent/'workload-experiences-20261104/evidence/ubuntu-01'
def tessellate(shape,tolerance):
 BRepMesh_IncrementalMesh(shape,tolerance,False,.35,True)
 ex=TopExp_Explorer(shape,TopAbs_FACE);values=[]
 while ex.More():
  face=TopoDS.Face_s(ex.Current());loc=TopLoc_Location();tri=BRep_Tool.Triangulation_s(face,loc)
  if tri:
   tr=loc.Transformation()
   for i in range(1,tri.NbTriangles()+1):
    a,b,c=tri.Triangle(i).Get()
    if face.Orientation()==TopAbs_REVERSED:b,c=c,b
    for k in (a,b,c):
     p=tri.Node(k).Transformed(tr);values.extend([p.X(),p.Y(),p.Z()])
  ex.Next()
 return values
def role(name,parent):
 s=(name+' '+parent).lower()
 for pattern,r in [('glaz','glazing'),('mullion','frames'),('door','frames'),('terrain|site|pad|driveway|patio','site'),('slab|deck|floor','floors'),('roof|canopy','roof'),('column|post|ramp|stairs','structure'),('wall|building|faculty|library|cabin|bridge|hull|garage','envelope')]:
  if re.search(pattern,s):return r
 return 'details'
def extract(name):
 path=E/(name+'.FCStd');parts=[];skipped=[]
 with zipfile.ZipFile(path) as z:
  root=ET.fromstring(z.read('Document.xml'));objects={o.get('name'):o for o in root.findall('.//ObjectData/Object')};parents={}
  for k,o in objects.items():
   for l in o.findall("./Properties/Property[@name='Group']/LinkList/Link"):parents[l.get('value')]=k
  def lineage(k):
   chain=[]
   while k in parents and parents[k] not in chain:k=parents[k];chain.append(k)
   return chain
  for k,o in objects.items():
   prop=o.find("./Properties/Property[@name='Shape']/Part")
   if prop is None:continue
   chain=lineage(k)
   if name=='house' and not any(g in chain for g in ['Site','Massing','DETAILING']):skipped.append({'id':k,'reason':'Reference/plan/duplicate construction layer excluded from presentation'});continue
   member=prop.get('file');shape=TopoDS_Shape();BRepTools.Read_s(shape,io.BytesIO(z.read(member)),BRep_Builder())
   if shape.IsNull():skipped.append({'id':k,'reason':'Null shape'});continue
   box=Bnd_Box();BRepBndLib.Add_s(shape,box);bounds=box.Get();span=max(bounds[j+3]-bounds[j] for j in range(3));values=tessellate(shape,max(span*.0004,1e-5))
   if not values:skipped.append({'id':k,'reason':'No faces'});continue
   label=o.find("./Properties/Property[@name='Label']/String").get('value');rr=role(k,' '.join(chain));m=re.search(r'(?:L|Slab_|Deck_)(\d+)',k);level=int(m.group(1)) if m else 0
   parts.append({'id':k,'name':label,'role':rr,'level':level,'source_group':' / '.join(reversed(chain)),'positions':base64.b64encode(struct.pack('<%sf'%len(values),*values)).decode(),'triangles':len(values)//9,'lower':[min(values[j::3]) for j in range(3)],'upper':[max(values[j::3]) for j in range(3)],'valid_solid_topology':BRepCheck_Analyzer(shape).IsValid(),'brep_sha256':hashlib.sha256(z.read(member)).hexdigest()})
 return {'id':name,'name':name.replace('-',' ').title(),'state':'Saved native CAD · concept study','units':'legacy source units' if name=='house' else 'mm','components':parts,'excluded':skipped,'native_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'limitations':['Native geometry retained; presentation materials are assigned by component role.','Unresolved openings, circulation and clashes require the AEC agent’s next design revision. No engineering certification.'],'source_file':name+'.FCStd'}
if __name__=='__main__':
 import argparse
 parser=argparse.ArgumentParser();parser.add_argument('--snapshot-root',type=Path,default=E);parser.add_argument('--output',type=Path,default=R/'data/native-projects.json');args=parser.parse_args();E=args.snapshot_root.resolve()
 projects=[extract(n) for n in ['house','office-park','parking-garage','college-campus','cruise-ship']]
 args.output.write_text(json.dumps(projects,separators=(',',':')))
 print(json.dumps([{'project':p['id'],'components':len(p['components']),'triangles':sum(c['triangles'] for c in p['components']),'excluded':len(p['excluded'])} for p in projects],indent=2))
