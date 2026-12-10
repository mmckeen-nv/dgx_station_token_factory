"""Admission for servers with preallocated KV pools, independent of idle pool VRAM."""
import math,re
CAPACITY=30
EMERGENCY_FREE_MIB=8192
CRITICAL_FREE_MIB=4096

def parse_metrics(text):
 def metric(name):
  vals=[]
  for line in text.splitlines():
   if line.startswith(name+'{') or line.startswith(name+' '):
    v=float(line.split()[-1])
    if not math.isfinite(v):raise ValueError('Nonfinite server metric')
    vals.append(v)
  if not vals:raise ValueError('Missing metric: '+name)
  return max(vals)
 return {'kv_fraction':metric('vllm:kv_cache_usage_perc'),'running':metric('vllm:num_requests_running'),'waiting':metric('vllm:num_requests_waiting')}

def choose_admission(free_mib,backends):
 if len(backends)!=2:raise ValueError('Both model health snapshots are required')
 kv=max(x['kv_fraction'] for x in backends.values())
 if not all(0<=x['kv_fraction']<=1 for x in backends.values()):raise ValueError('Invalid KV fraction')
 if free_mib<CRITICAL_FREE_MIB:return 0,'critical-free-vram'
 if free_mib<EMERGENCY_FREE_MIB:return 8,'emergency-free-vram'
 if kv>.98:return 8,'kv-critical'
 if kv>.96:return 16,'kv-high'
 return CAPACITY,'preallocated-kv-headroom'
