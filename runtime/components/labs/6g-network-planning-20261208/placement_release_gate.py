"""Independent data-only check for a worker-declared multi-transmitter release."""
import hashlib
import json
import math
import os
import stat
from pathlib import Path

from verify_plan import verify

LIMIT=12*1024**2


def read(root,rel,limit=LIMIT):
    p=Path(rel)
    if p.is_absolute() or '..' in p.parts or not p.parts:
        raise ValueError('Invalid release-relative path')
    flags=os.O_RDONLY|os.O_NOFOLLOW
    directory=os.open(root,flags|os.O_DIRECTORY)
    try:
        for name in p.parts[:-1]:
            child=os.open(name,flags|os.O_DIRECTORY,dir_fd=directory)
            os.close(directory);directory=child
        fd=os.open(p.name,flags|os.O_NONBLOCK,dir_fd=directory)
        with os.fdopen(fd,'rb') as stream:
            info=os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_size>limit:
                raise ValueError('Invalid release artifact '+str(p))
            raw=stream.read(limit+1)
        if len(raw)>limit:
            raise ValueError('Oversized release artifact '+str(p))
        return raw
    finally:
        os.close(directory)


def requested(root):
    if not (root/'experiment.json').exists():
        return False
    exp=json.loads(read(root,'experiment.json',65536))
    if any(isinstance(x,dict) and x.get('path')=='network-plan/plan.json' for x in exp.get('inputs',[])):
        return True
    if (root/'network-plan/plan.json').is_file():
        return isinstance(json.loads(read(root,'network-plan/plan.json')).get('placement_study'),dict)
    return False


def check(root):
    if not __debug__:
        raise RuntimeError('The independent checker requires enabled assertions')
    exp=json.loads(read(root,'experiment.json',65536))
    base='network-plan/'
    blob=read(root,base+'plan.json');digest=hashlib.sha256(blob).hexdigest()
    plan=json.loads(blob);study=plan['placement_study']
    inputs={item['path']:item['sha256'] for item in exp['inputs']}
    if inputs.get(base+'plan.json')!=digest:
        raise ValueError('Placement gate: bind the actual network-plan/plan.json and its SHA256 in experiment.inputs. Also bind your exact src/ placement proposal and SHA256 in experiment.sources. This study uses a multi-radio matrix; do not replace these bindings with old single-transmitter configs.')
    matched=[]
    for item in exp['sources']:
        if item['path'].startswith('src/') and item['sha256']==study['proposal_sha256']:
            proposal=read(root,item['path'],65536)
            if hashlib.sha256(proposal).hexdigest()==item['sha256'] and json.loads(proposal)==study['proposal']:
                matched.append(item['path'])
    if not matched:
        raise ValueError('Bind the worker-authored placement proposal in experiment.sources')
    raw=read(root,base+'links.json');links=json.loads(raw)
    if not (len(links['sites'])==72 and len(links['receivers'])==320 and links['frequency_hz']==28e9 and links['max_depth']==2):
        raise ValueError('Unexpected dimensions or RF geometry')
    if not 1<=len(plan['history'])<=1200 or not 3<=len(study['counts'])<=10:
        raise ValueError('Invalid replay dimensions')
    pins=json.loads(Path(__file__).with_name('placement_source_pins.json').read_text())
    if pins['cities'].get(links['city'])!=links['city_sha256']:
        raise ValueError('Unrecognized geographic source')
    rays=json.loads(read(root,base+'receiver-rays.json'))
    raw_sha=hashlib.sha256(raw).hexdigest()
    if rays.get('schema')!=1 or rays.get('links_sha256')!=raw_sha or len(rays['paths'])!=72:
        raise ValueError('Receiver rays are not bound to the traced link matrix')
    tested=0
    for i,row in enumerate(rays['paths']):
        if len(row)!=320 or len(links['gains'][i])!=320 or len(links['paths'][i])!=320:
            raise ValueError('Invalid receiver dimension')
        for j,paths in enumerate(row):
            if len(paths)!=links['paths'][i][j]:
                raise ValueError('Ray count does not match the traced matrix')
            gain=0
            for path in paths:
                if len(path['bounces'])>2 or not math.isfinite(path['gain']) or path['gain']<=0:
                    raise ValueError('Invalid traced path')
                points=[links['sites'][i],*path['bounces'],links['receivers'][j]]
                ns=sum(map(math.dist,points,points[1:]))*1e9/299792458
                # Exported float32 Sionna path coordinates and delays are rounded.
                if not math.isfinite(ns) or not math.isclose(ns,path['delay_ns'],abs_tol=.02,rel_tol=2e-6):
                    raise ValueError('Ray travel time disagrees with its geometric path length')
                gain+=path['gain'];tested+=1
            if not math.isclose(gain,links['gains'][i][j],rel_tol=1e-6,abs_tol=0):
                raise ValueError('Ray powers do not recover the submitted link gain')
    if 24 not in study['proposal']['counts'] or min(study['proposal']['counts'])>=24 or max(study['proposal']['counts'])<=24:
        raise ValueError('Fleet sweep must bracket 24 radios')
    if plan['threshold']!=-85 or not math.isclose(plan['noise_mw'],10**((-174+10*math.log10(20e6)+7)/10)):
        raise ValueError('The service or noise definition changed')
    receipt=verify(plan,raw)
    html=read(root,base+'index.html')
    if any((f'<meta name="{tag}" content="{val}"').encode() not in html[:1800] for tag,val in [
        ('radio-links',raw_sha),('radio-plan',digest),('swarm-output-preview',hashlib.sha256(read(root,base+'preview.png')).hexdigest())]):
        raise ValueError('Viewer is not bound to the checked plan/links/preview')
    known=pins['traces'].get(raw_sha)
    return dict(scope='Independent numerical replay of physically simulated coverage; no field calibration or guarantee of global optimality',
                result=receipt,proposal_sha256=study['proposal_sha256'],proposal_sources=matched,
                confirmed_ray_paths=tested,known_trace=known,links_sha256=raw_sha,plan_sha256=digest)
