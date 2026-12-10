"""Expose router configuration and runtime identity without making model requests."""
import json
from pathlib import Path
import tomllib
import urllib.request
from urllib.parse import urlsplit

LABELS=('model','model_id','location','status','series')


def read_json(url):
    with urllib.request.urlopen(url,timeout=2) as response:
        return json.load(response)


def hosted(status, names):
    config=status['config']
    for route in status['models']:
        if not route.get('id'):
            continue
        state=('Disabled' if not route.get('enabled') else 'Hosted routing off' if not config['enabled']
               else 'Available' if route.get('available') else 'Unavailable')
        yield (route['label'],route['id'],'Hosted',state,names.get(route['key'],route['id']))


def linux_local(router):
    config=json.loads((router/'routing-config.json').read_bytes())
    for name,port,expected in [('Beam',8005,'reflection/Beam-1.0-501B-A23B-NVFP4'),
                               (config['efficient_model_display_name'],8007,config['efficient_model_id'])]:
        try:
            ids=[m['id'] for m in read_json(f'http://__DGX_LOOPBACK__:{port}/v1/models')['data']]
            ident=ids[0] if ids else expected
            state='Serving' if ids else 'Unavailable'
        except (OSError,ValueError,KeyError):
            ident,state=expected,'Unavailable'
        yield (name,ident,'Local',state,ident)


def station_sources(config):
    for target in config['targets'].values():
        client=target['llm_client']
        base=config['llm_clients'][client]['base_url']
        url=urlsplit(base)
        if url.hostname not in ('__DGX_LOOPBACK__','localhost','::1'):
            continue
        # The exporter uses the route as its stable label even when vLLM's
        # model_name label is an alias of the published model ID.
        engine={'glm':'GLM','qwen':'Qwen'}.get(client,client)
        yield client,target['id'],engine,base.removesuffix('/').removesuffix('/v1')+'/metrics'


def station_local(config,registry,dedicated):
    active={m['id']:m for m in registry['models']}
    for client,ident,engine,_ in station_sources(config):
        row=active.get(ident,{})
        name=row.get('name') or ('Qwen3.8 27B' if ident=='qwen3.8-27b-nvfp4' else ident)
        state='Serving' if row.get('available') else 'Standby' if dedicated and client=='qwen' else 'Unavailable'
        yield (name,ident,'Local',state,engine)


def sample(site,router=None,names=None):
    base='http://__DGX_LOOPBACK__:3110'
    rows=[]
    try:
        if site=='station':
            config=tomllib.loads(Path('__DGX_SERVICE_ROOT__/config/switchyard.toml').read_text())
            registry=read_json(base+'/api/models')
            dedicated=Path('__DGX_OPT_ROOT__/staging/glm53-mtp/glm-dedicated').is_file()
            rows.extend(station_local(config,registry,dedicated))
        else:
            rows.extend(linux_local(router))
    except (OSError,ValueError,KeyError,TypeError):
        pass
    try:
        rows.extend(hosted(read_json(base+'/api/routing-view'),names or {}))
    except (OSError,ValueError,KeyError,TypeError):
        pass
    return rows
