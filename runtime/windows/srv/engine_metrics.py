import time,urllib.request,threading,datetime
last={};cached={};cached_at=0;lock=threading.Lock()
def snapshot():
 global cached,cached_at
 with lock:
  now=time.monotonic()
  if now-cached_at<2:return cached
  models=[];queries=hits=0
  for key,port in [('flint',18110),('beam',18112)]:
   try:
    text=urllib.request.urlopen(f'http://__DGX_LOOPBACK__:{port}/metrics',timeout=2).read().decode();v={}
    for line in text.splitlines():
     if line.startswith('vllm:'):
      k=line.split('{')[0].split(' ')[0]
      try:v[k]=v.get(k,0)+float(line.rsplit(' ',1)[1])
      except ValueError:pass
    tokens=v.get('vllm:generation_tokens_total',0);old=last.get(key);rate=max(0,(tokens-old[1])/(now-old[0])) if old else None;last[key]=(now,tokens)
    queries+=v.get('vllm:prefix_cache_queries_total',0);hits+=v.get('vllm:prefix_cache_hits_total',0)
    models.append({'model':key,'state':'ready' if old else 'warming','sampledAt':datetime.datetime.now(datetime.timezone.utc).isoformat(),'tokensPerSecond':rate,'kvCachePressure':v.get('vllm:kv_cache_usage_perc'),'running':v.get('vllm:num_requests_running'),'waiting':v.get('vllm:num_requests_waiting')})
   except Exception:models.append({'model':key,'state':'unavailable','tokensPerSecond':None})
  rates=[m['tokensPerSecond'] for m in models if m['tokensPerSecond'] is not None]
  cached={'sampledAt':datetime.datetime.now(datetime.timezone.utc).isoformat(),'state':'ready' if rates else 'unavailable','tokensPerSecond':sum(rates) if rates else None,'cacheHitRate':hits/queries if queries else None,'models':models};cached_at=now;return cached
