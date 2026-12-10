#!/usr/bin/env python3
"""Read-only GPU telemetry; the peer key is restricted to this exact query."""
import concurrent.futures,json,subprocess,time
from pathlib import Path
QUERY=['nvidia-smi','--query-gpu=utilization.gpu,memory.used,memory.total','--format=csv,noheader,nounits']
def main():
 root=Path.home();site=json.loads((root/'site.json').read_text());dest=root/'.local/state/swarm-ide/gpu-load.json';dest.parent.mkdir(parents=True,exist_ok=True)
 def sample(index):
  args=QUERY if index==0 else ['ssh','-o','BatchMode=yes','-o','IdentitiesOnly=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=3','-o','UserKnownHostsFile='+str(root/'secrets/metrics-known-hosts'),'-i',str(root/'secrets/metrics-peer'),site['user']+'@'+site['peer_host'],'gpu-metrics']
  try:
   result=subprocess.run(args,capture_output=True,text=True,timeout=5,check=True);vals=[float(x.strip()) for x in result.stdout.strip().splitlines()[0].split(',')]
   return {'station':index+1,'utilization':vals[0],'memoryUsedMiB':vals[1],'memoryTotalMiB':vals[2],'sampledAt':int(time.time()*1000)}
  except (OSError,ValueError,IndexError,subprocess.SubprocessError):return {'station':index+1,'utilization':None,'sampledAt':int(time.time()*1000)}
 with concurrent.futures.ThreadPoolExecutor(2) as pool:
  while True:
   rows=list(pool.map(sample,[0,1]));tmp=dest.with_suffix('.tmp');tmp.write_text(json.dumps(rows));tmp.replace(dest);time.sleep(2)
if __name__=='__main__':main()
