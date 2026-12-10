"""Independent reread of exported product and tooling STEP, not mesh metadata."""
from pathlib import Path
import json,hashlib
from OCP.STEPControl import STEPControl_Reader
from OCP.IFSelect import IFSelect_RetDone
from OCP.TopoDS import TopoDS_Iterator
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepGProp import BRepGProp
from OCP.GProp import GProp_GProps
from OCP.Bnd import Bnd_Box
from OCP.BRepBndLib import BRepBndLib
R=Path(__file__).resolve().parents[1]/'data/manufacturing'
p=next(p for p in json.loads((R/'projects.json').read_text()) if p['id']=='door-stamp')
result={'state':'independent CAD export reread; not forming/crash qualification','files':[]}
for name,group in [('door-assembly.step','product'),('door-draw-tools.step','tooling')]:
 r=STEPControl_Reader();assert r.ReadFile(str(R/name))==IFSelect_RetDone;r.TransferRoots();shape=r.OneShape();it=TopoDS_Iterator(shape);volumes=[]
 while it.More():
  s=it.Value();assert BRepCheck_Analyzer(s).IsValid();g=GProp_GProps();BRepGProp.VolumeProperties_s(s,g);assert abs(g.Mass())>0;volumes.append(abs(g.Mass()));it.Next()
 expected=[c for c in p['components'] if c['group']==group];assert len(volumes)==len(expected)
 for volume,c in zip(volumes,expected):assert abs(volume-c['volume_mm3'])/volume<1e-5
 bounds=Bnd_Box();BRepBndLib.AddOptimal_s(shape,bounds,False,False);b=bounds.Get();dims=[b[i+3]-b[i] for i in range(3)]
 if group=='product':assert dims[2]>150 and dims[2]<300 and 1000<dims[0]<1300 and 950<dims[1]<1150
 result['files'].append(dict(path=name,sha256=hashlib.sha256((R/name).read_bytes()).hexdigest(),solid_components=len(volumes),topology_valid=True,volume_agreement_relative_tolerance=1e-5,envelope_mm=dims))
(R/'door-export-verification.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result))
