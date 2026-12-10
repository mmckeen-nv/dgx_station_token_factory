"""Publish bounded Prometheus and broker metrics to the Windows host."""
import json
import os
import re
import time
import tomllib
import urllib.request
from collections import Counter
import math
import model_inventory
from pathlib import Path

STATE = Path('__DGX_SERVICE_ROOT__/state')
OUT = Path('/mnt/c/tools/swarm-grafana/spool')
ROUTER_CONFIG=Path('__DGX_SERVICE_ROOT__/config/switchyard.toml')
METRIC = re.compile(r'vllm:(?:generation_tokens_total|prompt_tokens_total|num_requests_(?:running|waiting)|kv_cache_usage_perc|prefix_cache_(?:hits|queries)_total|(?:time_to_first_token_seconds|e2e_request_latency_seconds|request_queue_time_seconds|inter_token_latency_seconds)_(?:sum|count|bucket))(?=[{ ])')
def snapshot():
    rows = []
    inventory=model_inventory.sample('station')
    for item in inventory:
        labels=','.join(k+'='+json.dumps(v) for k,v in zip(model_inventory.LABELS,item))
        rows.append('swarm_model_info{'+labels+'} 1')
    hosted_ids={ident for _,ident,location,_,_ in inventory if location=='Hosted'}
    tokens=Counter()
    missing_usage=set()
    try:
        sources=list(model_inventory.station_sources(tomllib.loads(ROUTER_CONFIG.read_text())))
    except (OSError,ValueError,KeyError):
        sources=[]
    for _,_,engine,endpoint in sources:
        good = False
        try:
            with urllib.request.urlopen(endpoint,timeout=3) as resp:
                for line in resp.read().decode().splitlines():
                    if METRIC.match(line):
                        name, value = line.rsplit(' ',1)
                        label='engine_name='+json.dumps(engine)
                        name = name.replace('{','{'+label+',',1) if '{' in name else name+'{'+label+'}'
                        rows.append(name+' '+value)
                        good = True
        except (OSError, ValueError): pass
        rows.append(f'station_engine_readable{{engine_name="{engine}"}} {int(good)}')
    cutoff = time.time() - 300
    calls, routes = Counter(), Counter()
    workers, done, starts = set(), set(), set()
    queue_seconds = []
    for path in (STATE/'inference-events.previous.jsonl',STATE/'inference-events.jsonl'):
        try:
            if path.stat().st_mtime < cutoff:continue
            with path.open('rb') as f:
                for line in f:
                    try:e=json.loads(line)
                    except (TypeError,ValueError):continue
                    if not cutoff < e.get('at',0) <= time.time():continue
                    rid=e.get('request_id')
                    if not rid:continue
                    model=e.get('served_model') or 'unknown'
                    if not re.fullmatch(r'[A-Za-z0-9._/-]{1,120}',model):continue
                    if e.get('kind')=='request' and rid not in starts:
                        starts.add(rid)
                        reason=(e.get('routing') or {}).get('reason','unspecified')
                        if not isinstance(reason,str) or not re.fullmatch(r'[a-z-]{1,40}',reason):reason='other'
                        routes[(model,reason)]+=1
                        q=e.get('queue_s')
                        if isinstance(q,(int,float)) and math.isfinite(q) and q>=0:queue_seconds.append(q)
                    if e.get('kind')=='complete' and e.get('status')==200 and rid not in done:
                        done.add(rid)
                        calls[model]+=1
                        if model in hosted_ids:
                            count=e.get('completion_tokens')
                            if type(count) is int and count>=0:tokens[model]+=count
                            else:missing_usage.add(model)
                        if e.get('worker'):workers.add(e['worker'])
        except FileNotFoundError:continue
    if (STATE/'inference-events.jsonl').is_file():
        for model in sorted(hosted_ids-missing_usage):
            rows.append(f'station_hosted_completion_tokens_5m{{model_id={json.dumps(model)}}} {tokens[model]}')
        rows.append(f'station_workers_with_reply_5m {len(workers)}')
        rows.append(f'station_routes_5m {len(starts)}')
        rows.extend(f'station_model_replies_5m{{model={json.dumps(model)}}} {n}' for model,n in calls.items())
        rows.extend(f'station_route_reason_5m{{model={json.dumps(model)},reason={json.dumps(reason)}}} {n}' for (model,reason),n in routes.items())
        if queue_seconds:
            rows.append(f'station_broker_mean_wait_seconds_5m {sum(queue_seconds)/len(queue_seconds)}')
    rows.append(f'station_sample_timestamp_seconds {time.time()}')
    tmp=OUT/'sample.tmp'
    tmp.write_text('\n'.join(rows)+'\n')
    os.replace(tmp,OUT/'sample.prom')
if __name__=='__main__':
    while True:
        snapshot()
        time.sleep(12)
