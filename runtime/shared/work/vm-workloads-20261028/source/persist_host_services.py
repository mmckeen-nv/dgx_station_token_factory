from pathlib import Path
p=Path.home()/'.config/systemd/user';p.mkdir(parents=True,exist_ok=True);w=p/'default.target.wants';w.mkdir(exist_ok=True)
for name,script in [('vm-workload-package-proxy','package_proxy.py'),('vm-workload-model-gateway','model_gateway.py')]:
 if name.endswith('model-gateway') and not Path('__DGX_LINUX_HOME__/work/flint-beam-routing-20261027/routed_transport.py').exists():continue
 unit=p/(name+'.service');unit.write_text('[Unit]\nDescription=Private Ubuntu Hermes '+name+'\nAfter=network-online.target\n[Service]\nExecStart=/usr/bin/python3 __DGX_LINUX_HOME__/work/vm-workloads-20261028/source/'+script+'\nRestart=always\nRestartSec=10\n[Install]\nWantedBy=default.target\n')
 link=w/unit.name
 if not link.exists():link.symlink_to(unit)
print('Boot definitions saved without restarting active processes.')
