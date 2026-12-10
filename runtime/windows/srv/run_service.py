import os,sys,runpy
from pathlib import Path
R=Path(__file__).resolve().parent;name=sys.argv[1]
sys.stdout=open(R/'logs'/f'{name}.stdout.log','a',buffering=1,encoding='utf-8');sys.stderr=open(R/'logs'/f'{name}.stderr.log','a',buffering=1,encoding='utf-8')
os.environ['PYTHONUTF8']='1'
if name=='catalog':
 script=R/'source/snapshot/work/fleet-project-work-20261027/artifact_service.py'
 sys.path.insert(0,str(script.parent));sys.argv=[str(script),'--fleet-root',str(R/'fleet'),'--store',str(R/'outputs/catalog'),'--port','13107','--bind','__DGX_LOOPBACK__']
elif name=='factory':script=R/'factory_service.py';sys.argv=[str(script)]
elif name=='constellation':script=R/'dev_host.py';sys.argv=[str(script)]
else:raise ValueError(name)
runpy.run_path(str(script),run_name='__main__')
