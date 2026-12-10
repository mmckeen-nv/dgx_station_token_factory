"""Read-only capability report in the worker's own environment; does not install or run solvers."""
import argparse,json,platform,importlib.util,shutil,datetime
p=argparse.ArgumentParser();p.add_argument('--output',required=True);a=p.parse_args()
report={'observed_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'platform':platform.platform(),'architecture':platform.machine(),'python':platform.python_version(),'executables':{x:shutil.which(x) for x in ['ccx','gmsh','FreeCAD','blender']},'modules':{x:bool(importlib.util.find_spec(x)) for x in ['pychrono','numpy','scipy','gmsh','OCP']},'solver_version_verified':False,'calibration_verified':False,'note':'Presence is not compatibility, solver validation or physical accuracy. Run owned benchmark cases only after the existing worker resumes.'}
with open(a.output,'w') as f:json.dump(report,f,indent=2)
print('Capability report saved; no solver executed')
