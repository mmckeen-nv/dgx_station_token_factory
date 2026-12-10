"""Install the dedicated guest gateway from its protected Station staging directory (WSL root)."""
import os
from pathlib import Path
import shutil
import subprocess

stage = Path('/mnt/c/tools/cfd-pilot')
conf = Path('/etc/tokenfactory-cfd')
conf.mkdir(exist_ok=True, mode=0o700)
os.chmod(conf, 0o700)
for name,target in [('private/guest-token',conf/'guest-token'),('tools.txt',conf/'tools.txt'),('guest_broker.py',Path('__DGX_OPT_ROOT__/cfd_guest_gateway.py')),('cfd_station_gateway.py',Path('__DGX_OPT_ROOT__/cfd_station_gateway.py')),('cfd-guest-broker.service',Path('/etc/systemd/system/cfd-guest-broker.service'))]:
    shutil.copyfile(stage/name,target)
    target.chmod(0o600 if name.startswith('private') else 0o644)
subprocess.run(['systemctl','daemon-reload'],check=True)
subprocess.run(['systemctl','enable','--now','cfd-guest-broker.service'],check=True)
