from pathlib import Path
import shutil,os,json
W=Path('__DGX_SERVICE_ROOT__');S=W/'source/snapshot/work';T=Path('__DGX_OPT_ROOT__/lab-tools');T.mkdir(exist_ok=True)
for name in ['fusion-pulse-lab','automotive-factory']:
 shutil.copytree(S/name,T/name,dirs_exist_ok=True,ignore=shutil.ignore_patterns('__pycache__','node_modules','runtime'))
F=T/'fusion-pulse-lab';(F/'runtime').mkdir(exist_ok=True);(F/'runtime/venv').symlink_to('__DGX_OPT_ROOT__/cpu-venv',target_is_directory=True) if not (F/'runtime/venv').exists() else None
for ident in ['ubuntu-05','windows-01']:
 b=Path('__DGX_STATE_ROOT__/workers')/ident
 if ident=='ubuntu-05':
  for d in ['fusion-state','fusion-cache']:(b/d).mkdir(exist_ok=True);os.chown(b/d,1000,1000)
  home=b/'home/workloads';(home/'deliverables').mkdir(parents=True,exist_ok=True)
  link=home/'deliverables/fusion-pulse'
  if not link.is_symlink():link.symlink_to('/workspace/deliverables/job-900001',target_is_directory=True)
  os.chown(home,1000,1000);os.chown(home/'deliverables',1000,1000)
  note='The original CPU experiment tool is mounted at /home/worker/workloads/fusion-pulse-lab/worker/pulse.py. Run it with __DGX_OPT_ROOT__/venv/bin/python. Read worker/EQUILIBRIUM.md and use status/run/publish; the source is read-only. State and compilation cache are writable separately; all experiment outputs publish to this current job. Diagnose compatibility errors rather than bypassing numerical checks.'
 else:
  note='Original factory engine, validators and tool Python sources are available read-only at __DGX_OPT_ROOT__/lab-tools/automotive-factory. Windows .cmd wrappers are not executable here; call their underlying Python entrypoints with the CPU Python interpreter. Existing imported designs are historical; do not overwrite old runs. Live integration is being qualified; do not claim an expansion is purchased until the accepted live state and financial receipt confirm it.'
 p=b/'workspace/PLATFORM-TOOLS.md';p.write_text(note);os.chown(p,1000,1000)
print('Prepared original lab tools without changing designs')
