#!/usr/bin/env python3
"""Check external model files and launch the pinned local model configuration."""
import argparse,json,os,subprocess
from pathlib import Path
from installer import atomic_json,config_read,digest,run
def main():
 p=argparse.ArgumentParser();p.add_argument('--config',required=True,type=Path);p.add_argument('action',choices=['verify','start']);p.add_argument('model',choices=['beam','flint','muse']);a=p.parse_args();c=config_read(a.config);root=Path(c['root'])
 if not (root/'.installer-owner.json').is_file():raise RuntimeError('Install the owned application directory before qualifying models')
 weights=Path(c[a.model+'_weights'] or root/'external-models'/a.model)
 lockfile=Path(__file__).parent/'model-locks'/f'{a.model}.json';lock=json.loads(lockfile.read_text());fingerprints={}
 for f in lock['files']:
  path=weights/f['path']
  if not path.is_file() or (f.get('bytes') is not None and path.stat().st_size!=f['bytes']):raise RuntimeError('Missing or wrong-sized model file: '+f['path'])
  if a.action=='verify' and f.get('sha256') and digest(path)!=f['sha256']:raise RuntimeError('Model checksum mismatch: '+f['path'])
  stat=path.stat();fingerprints[f['path']]={'bytes':stat.st_size,'mtime_ns':stat.st_mtime_ns}
 receipt=root/('model-verification-'+a.model+'.json');proof={'weights':str(weights),'lock_sha256':digest(lockfile),'files':fingerprints}
 if a.action=='verify':atomic_json(receipt,proof);print(a.model+' externally supplied model files verified');return
 if not receipt.exists() or json.loads(receipt.read_text())!=proof:raise RuntimeError('Run model verification first; files/configuration changed or a receipt is missing')
 if not c.get('gpu_cdi'):raise RuntimeError('Set the actual local GPU CDI identity in the site configuration')
 if a.model in {'flint','muse'} and c['role']!='core':raise RuntimeError('Flint belongs on the core')
 env={**os.environ,'HOME':str(root),'GPU_CDI':c['gpu_cdi'],'BEAM_RANK':'0' if c['role']=='core' else '1','BEAM_MASTER':c['core_fabric'],'BEAM_INTERFACE':c['fabric_interface'],'BEAM_HCA':c['fabric_hca'],'BEAM_GID_INDEX':str(c['fabric_gid']),'MUSE_IMAGE':'sha256:72890be9458b62fc5c9705cd1f2fc706a510befe3ab3de851148ae226aabac47','FLINT_IMAGE':'sha256:72890be9458b62fc5c9705cd1f2fc706a510befe3ab3de851148ae226aabac47'}
 run(['bash',root/'bin'/('launch-'+a.model+'.sh')],env=env)
if __name__=='__main__':main()
