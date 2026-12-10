"""Run inside the assigned worker. Never import worker code on the host."""
import base64,hashlib,io,json,math,os,shutil,struct,subprocess,sys,zipfile
from collections import Counter
from pathlib import Path
import numpy as np
tool=Path(__file__).resolve().parent
root=Path(sys.argv[1]).resolve(); out=root/'tire-engineering';out.mkdir(exist_ok=True)
src=root/'src'/'airless_tire_model.py'
if not src.is_file(): src=tool/'airless_tire_model.py'
sys.path.insert(0,str(src.parent))
import airless_tire_model as sim
p=sim.TireParams(); params={k:getattr(p,k) for k in ('R_t','R_h','N_spokes','t_tread','width')};params.update(bore_radius=p.R_h*.67,web=4)
(out/'parameters.scad').write_text(''.join(f'{k}={v};\n' for k,v in params.items()))
shutil.copy(tool/'tire.scad',out/'tire.scad')
for view,fn in [('solid','tire.stl'),('front','front.dxf'),('section','section-AA.dxf'),('front','front.svg'),('section','section.svg')]:
 cmd=['openscad','-D',f'view="{view}"','-o',fn,'tire.scad']
 if fn.endswith('.stl'):cmd[1:1]=['--export-format','binstl']
 subprocess.run(cmd,cwd=out,check=True)
mesh=(out/'tire.stl').read_bytes();nf=struct.unpack_from('<I',mesh,80)[0];assert len(mesh)==84+50*nf
edges=Counter();vs=[]
for i in range(nf):
 tri=struct.unpack_from('<12f',mesh,84+50*i)[3:];verts=[tuple(tri[j:j+3]) for j in (0,3,6)];vs+=verts
 for j in range(3):edges[tuple(sorted((verts[j],verts[(j+1)%3])))]+=1
extent=np.ptp(np.array(vs),axis=0);assert set(edges.values())=={2} and np.allclose(extent,[2*p.R_t+p.t_tread]*2+[p.width],atol=.1)
runs=[]
for terrain in ('flat','rough2'):
 for delta in (5,15,25):
  s=sim.solve_equilibrium(p,delta,n_ring=96,terrain=terrain,iters=180,tol=1e-3)
  x=np.linspace(-170,170,341);s['ground']=np.column_stack([x,sim.terrain_profile(terrain,x)]).tolist()
  assert np.isfinite(s['nodes']).all() and np.isfinite(s['F_vertical']) and s['F_vertical']>0
  s['converged']=s['max_free_grad']<=.001;runs.append(s)
(out/'states.json').write_text(json.dumps(runs,indent=None,allow_nan=False))
shutil.copy(src,out/'airless_tire_model.py');shutil.copy(__file__,out/'build.py')
receipt={'solver_sha256':hashlib.sha256((out/'airless_tire_model.py').read_bytes()).hexdigest(),'triangles':nf,'bounds_mm':list(extent),'edges_have_two_incident_faces':True,'parameters':params,'solver':vars(p),'cad_assumptions':['bore radius and web thickness are illustrative; k_spoke is prescribed independently'],'scope':'2D quasi-static contact, not 3D FEA, rolling, fatigue, or weather validation','cases':[{'terrain':s['terrain'],'delta_mm':s['delta_mm'],'force_N_per_mm':s['F_vertical'],'max_free_gradient':s['max_free_grad'],'converged':s['converged']} for s in runs]}
(out/'receipt.json').write_text(json.dumps(receipt,indent=2))
def svg(name):
 import xml.etree.ElementTree as ET
 el=ET.parse(out/name).getroot();return el.attrib['viewBox'],next(e for e in el.iter() if e.tag.endswith('}path')).attrib['d']
a,b=svg('front.svg'),svg('section.svg')
sheet=f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 850 450"><rect width="850" height="450" fill="#102131"/><g fill="#e8eee9" font-family="sans-serif"><text x="32" y="38" font-size="23">Spoke-ring tire | Orthographic drawing</text><text x="32" y="414">01 / FRONT   ·   Ø{extent[0]:g} OD   ·   Ø{2*p.R_h:g} hub   ·   {p.N_spokes} webs</text><text x="525" y="414">02 / A–A   ·   width {p.width:g} mm</text></g>'''
for x,y,w,h,(vb,path) in [(35,57,350,323,a),(510,70,230,309,b)]:
 sheet+=f'<svg x="{x}" y="{y}" width="{w}" height="{h}" viewBox="{vb}"><path d="{path}" fill="#759ba8" stroke="#ccf8ff" stroke-width="1" fill-rule="evenodd"/></svg>'
sheet+='<g fill="none" stroke="#afda72" stroke-dasharray="5 4"><path d="M36 218h355"/></g><g fill="#d9eea6" font-family="sans-serif"><text x="36" y="213">A</text><text x="372" y="213">A</text></g></svg>'
(out/'drawing.svg').write_text(sheet)
shutil.copy(tool/'page.html',out/'page.html')
(out/'README.txt').write_text('Lengths: mm. Forces: N/mm of tire width. Open tire.scad beside parameters.scad in OpenSCAD. DXF units are mm. To rerun the 6 equilibrium solves and regenerate all exports: install OpenSCAD CLI and Python with NumPy; from the extracted directory run python build.py ./reproduction. Use tire-studio.html in the reproduction folder. Gravity, rolling, fatigue, and snow/ice are not simulated.')
with zipfile.ZipFile(out/'kit.zip','w',zipfile.ZIP_DEFLATED) as z:
 for f in sorted(out.iterdir()):
  if f.name not in ('kit.zip','index.html'):z.write(f,f.name)
pack=lambda f:base64.b64encode((out/f).read_bytes()).decode()
html=(tool/'page.html').read_text().replace('__MESH__',pack('tire.stl')).replace('__KIT__',pack('kit.zip')).replace('__DRAWING__',sheet).replace('__SIM__',json.dumps(runs,separators=(',',':'))).replace('__RECEIPT__',json.dumps(receipt))
dest=root/'tire-studio.html';temp=dest.with_suffix('.pending');temp.write_text(html);temp.replace(dest)
print(json.dumps(receipt))
