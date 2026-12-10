import hashlib,json,pathlib,tempfile,time,argparse
from city_radio import validate_city,create_scene,ground_height,dr
dr.set_thread_count(4)
root=pathlib.Path(__file__).parent
parser=argparse.ArgumentParser();parser.add_argument('--directory',type=pathlib.Path,default=root/'data');parser.add_argument('--output',type=pathlib.Path,default=root/'validation/city-mesh-checks.json');args=parser.parse_args()
checks=[]
for path in sorted(args.directory.glob('*.json')):
 if path.name.startswith('.'):continue
 city=json.loads(path.read_text())
 if 'buildings' not in city:continue
 start=time.perf_counter()
 try:
  mats,buildings=validate_city(city,28e9)
  with tempfile.TemporaryDirectory(prefix='city-mesh-check-') as d:
   scene,triangles=create_scene(city,{'frequency_hz':28e9,'transmitters':[],'receivers':[]},pathlib.Path(d),mats,buildings)
   check={'city':city['id'],'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'geometry_revision':city.get('geometry_revision'),'buildings':len(buildings),'triangles':triangles,'terrain_grid':[city['terrain']['nx'],city['terrain']['ny']],'mesh_build_seconds':time.perf_counter()-start,'source_geometry_valid':True,'scope':'Input conversion validation only; no worker experiment or coverage inference'}
 except Exception as e:check={'city':city['id'],'source_geometry_valid':False,'error':str(e)}
 checks.append(check);print(json.dumps(check),flush=True)
args.output.write_text(json.dumps(checks,indent=2)+'\n')
raise SystemExit(0 if all(c['source_geometry_valid'] for c in checks) else 1)
