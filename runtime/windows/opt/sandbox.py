"""Worker namespace boundary: no host mounts, no external network, one inference socket."""
from pathlib import Path
R=Path('__DGX_STATE_ROOT__');T=Path('__DGX_OPT_ROOT__')
def command(worker,args):
 b=R/'workers'/worker
 cmd=['setpriv','--reuid=1000','--regid=1000','--clear-groups','bwrap','--unshare-all','--die-with-parent','--new-session','--cap-drop','ALL','--uid','1000','--gid','1000','--ro-bind','/usr','/usr','--symlink','usr/bin','/bin','--symlink','usr/sbin','/sbin','--symlink','usr/lib','/lib','--proc','/proc','--dev','/dev','--tmpfs','/tmp','--dir','/run','--dir','/etc','--ro-bind','/etc/hosts','/etc/hosts','--ro-bind','/etc/fonts','/etc/fonts','--ro-bind','__DGX_OPT_ROOT__/lab-tools/worker-identity/passwd','/etc/passwd','--ro-bind','__DGX_OPT_ROOT__/lab-tools/worker-identity/group','/etc/group','--ro-bind','/etc/ld.so.cache','/etc/ld.so.cache','--dir','__DGX_OPT_ROOT__','--bind',str(b/'workspace'),'/workspace','--bind',str(b/'home'),'/home/worker','--ro-bind',str(b/'state/model.sock'),'/run/model.sock','--ro-bind',str(b/'state'),'/run/worker-control','--chdir','/workspace','--clearenv','--setenv','HOME','/home/worker','--setenv','LANG','C.UTF-8','--setenv','TERM','dumb','--setenv','PATH','/usr/bin:/bin']
 for name in ['cad','lab-tools','fusion-equilibrium-env','python','hermes','harnesses','node-v24.11.1-linux-arm64','worker_http.py','worker_entry.sh']:
  if (T/name).exists():cmd+=['--ro-bind',str(T/name),str(T/name)]
 cmd+=['--ro-bind','__DGX_OPT_ROOT__/cpu-venv','__DGX_OPT_ROOT__/venv','--ro-bind','__DGX_OPT_ROOT__/cpu-venv','__DGX_OPT_ROOT__/cpu-venv']
 if worker=='ubuntu-05':
  tools='__DGX_OPT_ROOT__/lab-tools/fusion-pulse-lab'
  cmd+=['--ro-bind',tools,'/home/worker/workloads/fusion-pulse-lab','--bind',str(b/'fusion-state'),'/home/worker/workloads/fusion-pulse-lab/worker-state','--bind',str(b/'fusion-cache'),'/home/worker/workloads/fusion-pulse-lab/runtime/jax-cache','--bind',str(b/'fusion-equilibria'),'/home/worker/workloads/fusion-pulse-lab/runtime/equilibria']
 if worker=='windows-01':cmd+=['--ro-bind','__DGX_SERVICE_ROOT__/state/factory-worker-control','/run/factory-control']
 for name in ['lib64']:
  if Path('/'+name).exists():cmd+=['--ro-bind','/'+name,'/'+name]
 return cmd+['/bin/bash','__DGX_OPT_ROOT__/worker_entry.sh',*args]
