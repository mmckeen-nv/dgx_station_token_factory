from pathlib import Path
import shutil, subprocess
r=Path('/mnt/c/tools/swarm-grafana')
shutil.copyfile(r/'model_inventory.py','__DGX_OPT_ROOT__/model_inventory.py')
shutil.copyfile(r/'collect_wsl.py','__DGX_OPT_ROOT__/grafana-collect.py')
shutil.copyfile(r/'station-collector.service','/etc/systemd/system/station-collector.service')
p=Path('__DGX_SERVICE_ROOT__/source/snapshot/work/sphere-dashboard/public/architecture.js')
s=p.read_text();marker='nav.append(button);'
if 'station-grafana-button' not in s:
    assert s.count(marker)==1
    src=s.replace(marker,marker+"""
 const monitoring=document.createElement('button');monitoring.type='button';monitoring.id='station-grafana-button';monitoring.className=button.className;monitoring.textContent='Grafana';monitoring.setAttribute('aria-label','Open Windows Station Grafana');monitoring.onpointerdown=e=>e.stopPropagation();monitoring.onclick=()=>{const u=new URL(location.href);u.port=location.port==='23110'?'23311':'3311';u.pathname='/d/windows-swarm/windows-station-swarm-telemetry';u.search='';u.hash='';location.assign(u.href)};nav.append(monitoring);
""")
    tmp=p.with_suffix('.grafana-tmp.js');shutil.copy2(p,tmp);tmp.write_text(src);subprocess.run(['node','--check',str(tmp)],check=True);tmp.replace(p)
css=p.with_suffix('.css');s=css.read_text()
if '#station-grafana-button' not in s:
    assert '#architecture-view-toggle{' in s
    css.write_text(s.replace('#architecture-view-toggle{','#station-grafana-button,#architecture-view-toggle{'))
subprocess.run(['systemctl','daemon-reload'],check=True)
subprocess.run(['systemctl','enable','--now','station-collector'],check=True)
