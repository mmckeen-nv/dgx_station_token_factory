#!/usr/bin/env python3
"""Install the bundled Ubuntu host prerequisites using an isolated local APT source."""
import argparse,hashlib,json,os,platform,subprocess,tempfile
from pathlib import Path
from installer import digest,run
HOST=['git','curl','ca-certificates','openssl','python3','python3-venv','python3-pil','python3-yaml','python3-jsonschema','jq','rsync','qemu-system-arm','qemu-utils','qemu-efi-aarch64','cloud-image-utils','rdma-core','ibverbs-utils']
def main():
 p=argparse.ArgumentParser();p.add_argument('--bundle',type=Path,default=Path(__file__).parent);p.add_argument('--platform',action='store_true');p.add_argument('action',choices=['check','resolve','install']);a=p.parse_args();bundle=a.bundle.resolve();folder='platform-apt' if a.platform else 'apt';lock=json.loads((bundle/folder/'apt-lock.json').read_text())
 for item in lock['packages']:
  path=bundle/folder/item['file']
  if path.stat().st_size!=item['bytes'] or digest(path)!=item['sha256']:raise RuntimeError('OS package checksum mismatch')
 if a.action=='check':print(str(len(lock['packages']))+' Ubuntu packages verified');return
 osr=platform.freedesktop_os_release()
 if (a.action=='install' and os.geteuid()!=0) or osr.get('ID')!='ubuntu' or osr.get('VERSION_ID')!='24.04' or platform.machine()!='aarch64':raise RuntimeError('Requires Ubuntu 24.04 ARM64; installation requires sudo')
 with tempfile.TemporaryDirectory(prefix='dgx-demo-apt-',dir='/var/tmp') as tmp:
  root=Path(tmp);(root/'lists/partial').mkdir(parents=True);(root/'archives/partial').mkdir(parents=True);records=[]
  for item in lock['packages']:
   source=bundle/folder/item['file'];(root/item['file']).symlink_to(source)
   control=subprocess.check_output(['dpkg-deb','--field',source],text=True)
   records.append(control.rstrip()+'\nFilename: ./'+item['file']+'\nSize: '+str(item['bytes'])+'\nSHA256: '+item['sha256']+'\n\n')
  (root/'Packages').write_text(''.join(records));sources=root/'sources.list';sources.write_text('deb [trusted=yes] file:'+str(root)+' ./\n')
  flags=['-o','Dir::Etc::sourcelist='+str(sources),'-o','Dir::Etc::sourceparts=-','-o','Dir::State::lists='+str(root/'lists'),'-o','Dir::Cache::archives='+str(root/'archives'),'-o','Dir::Cache::pkgcache=','-o','Dir::Cache::srcpkgcache=','-o','APT::Sandbox::User=root']
  env={**os.environ,'DEBIAN_FRONTEND':'noninteractive','NEEDRESTART_MODE':'l'}
  run(['apt-get',*flags,'update'],env=env)
  if a.action=='resolve':
   run(['apt-get',*flags,'-o','Dir::State::status=/dev/null','-o','Debug::NoLocking=true','--simulate','--no-remove','--no-install-recommends','install',*lock['requested']],env=env)
   print('OFFLINE_APT_EMPTY_HOST_DEPENDENCY_CLOSURE_PASSED');return
  selected=lock['requested'] if a.platform else HOST
  run(['apt-get',*flags,'--simulate','--no-remove','--no-install-recommends','install',*selected],env=env)
  run(['apt-get',*flags,'--yes','--no-remove','--no-install-recommends','install',*selected],env=env)
 print('Selected host packages installed from the verified local cache. The NVIDIA kernel driver remains a platform prerequisite.')
if __name__=='__main__':main()
