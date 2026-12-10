#!/usr/bin/env python3
"""Read-only bounded numerical inspection. No solver, inference or design choices."""
import argparse,hashlib,json,math,statistics
from pathlib import Path

def summary(path):
 if path.stat().st_size>32*1024**2:raise ValueError('Result exceeds the32MiB interface bound; preserve raw evidence and create a declared smaller vertex export.')
 data=path.read_bytes();r=json.loads(data);rxs=r.get('receivers',[]);power=[x['received_power_dbm'] for x in rxs if isinstance(x.get('received_power_dbm'),(float,int)) and math.isfinite(x['received_power_dbm'])]
 s=r.get('solver',{});v=r.get('visualization',{})
 out={'file':str(path),'bytes':len(data),'sha256':hashlib.sha256(data).hexdigest(),'run_id':r.get('run_id'),'city_id':r.get('city_id'),'city_file_sha256':r.get('input_hashes',{}).get('city_file_sha256'),'geometry_revision':r.get('geometry_revision'),'frequency_hz':r.get('frequency_hz'),'transmitter_count':len(r.get('transmitters',[])),'receiver_count':len(rxs),'receivers_with_paths':len(power),'receivers_without_paths':len(rxs)-len(power),'received_power_dbm':{'minimum':min(power) if power else None,'median':statistics.median(power) if power else None,'maximum':max(power) if power else None},'solver':{k:s.get(k) for k in ['name','version','backend','threads','runtime_s','scene_build_s','samples_per_src','max_depth','max_num_paths_per_src','path_count','path_depth_histogram','interaction_histogram','candidate_generation','receiver_batch_size_effective']},'visualization':v,'recorded_path_count':sum(len(x.get('paths',[])) for x in rxs),'sample_receivers':[{'id':x.get('id'),'position_m':x.get('position_m'),'received_power_dbm':x.get('received_power_dbm'),'computed_path_count':x.get('computed_path_count',sum(t.get('path_count',0) for t in x.get('links',[]))),'exported_path_count':len(x.get('paths',[]))} for x in rxs[:5]],'scope':'Bounded factual inspection only; samples are not the whole coverage distribution. No site calibration or scientific conclusion is implied.'}
 return out
if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('result',type=Path);a=p.parse_args();text=json.dumps(summary(a.result),indent=2,allow_nan=False)
 if len(text)>12000:raise SystemExit('Metadata unexpectedly large; inspect chosen fields with a bounded script.')
 print(text)
