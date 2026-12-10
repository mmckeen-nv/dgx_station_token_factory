#!/usr/bin/env python3
"""Operator instrument benchmark on a synthetic room, never a worker experiment."""
import json, pathlib, resource, time
from validate_tool import scene,config
from city_radio import simulate

def quad(points,material='metal'):
 return {'material_id':material,'vertices_m':points,'faces':[[0,1,2],[0,2,3]]}
# Closed rectangular room, allowing known multi-bounce specular paths; one internal glass slab.
walls=[quad([[0,0,0],[0,60,0],[0,60,20],[0,0,20]]),quad([[40,60,0],[40,0,0],[40,0,20],[40,60,20]]),quad([[40,0,0],[0,0,0],[0,0,20],[40,0,20]]),quad([[0,60,0],[40,60,0],[40,60,20],[0,60,20]]),quad([[0,0,0],[40,0,0],[40,60,0],[0,60,0]]),quad([[0,60,20],[40,60,20],[40,0,20],[0,0,20]]),quad([[20,0,0],[20,60,0],[20,60,20],[20,0,20]],'glass')]
city=scene(walls);receivers=[[2+3*x,3+4*y,1.5] for y in range(12) for x in range(12)]
rows=[]
receipt=pathlib.Path("benchmark-receipt.json")
for samples,depth in [(10000,2),(50000,4),(200000,5),(1000000,5)]:
 cfg=config([10,10,8],receivers,depth=depth,refraction=True,samples=samples);cfg['solver']['max_num_paths_per_src']=32768;cfg['visualization']={'max_paths_total':20000}
 result=simulate(city,cfg);encoded=json.dumps(result,separators=(',',':'),allow_nan=False).encode();row={'launch_samples_per_tx':samples,'max_depth':depth,'receivers':len(receivers),'threads':result['solver']['threads'],'runtime_s':result['solver']['runtime_s'],'max_rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,'computed_paths':result['solver']['path_count'],'exported_paths':result['visualization']['exported_path_count'],'path_depth_histogram':result['solver']['path_depth_histogram'],'interactions':result['solver']['interaction_histogram'],'compact_result_bytes':len(encoded)};rows.append(row);print(json.dumps(row),flush=True);receipt.write_text(json.dumps({'scope':'Operator synthetic-room tool capacity benchmark only; not a city calibration or worker experiment','rows':rows},indent=2)+'\n')
 if row['runtime_s']>90:break
pathlib.Path('benchmark-receipt.json').write_text(json.dumps({'scope':'Operator synthetic-room tool capacity benchmark only; not a city calibration or worker experiment','rows':rows},indent=2)+'\n')
