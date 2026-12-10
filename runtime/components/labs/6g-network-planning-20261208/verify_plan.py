"""Independently replay the saved placements and powers against the Sionna link matrix."""
import argparse
import hashlib
import json
import math
from pathlib import Path


def verify(plan, raw):
    links=json.loads(raw)
    assert hashlib.sha256(raw).hexdigest()==plan['links_sha256']
    assert plan['sites']==links['sites'] and plan['receivers']==links['receivers']
    assert sum(map(sum,links['paths']))==plan['valid_paths']
    noise=10**((-174+10*math.log10(20e6)+7)/10)
    study=plan.get('placement_study')
    if study:
        x0,y0=links['bounds'][:2]
        held={i for i,(x,y,z) in enumerate(links['receivers'])
              if (3*math.floor((x-x0)/100)+math.floor((y-y0)/100))%5==0}
        assert sorted(held)==study['holdout_indices'] and len(held)==plan['holdout']
        steps={r['baseline_step']:r for r in study['counts']}
    else:
        held=set(range(0,len(links['receivers']),5))
    prev=None
    for j,step in enumerate(plan['history']):
        sites,powers=step['sites'],step['mw']
        if study and j in steps:
            prev=None
            assert sites==list(range(steps[j]['count']))
        assert len(sites)==len(set(sites))==len(powers)==(step['count'] if study else 24)
        assert all(0<=s<len(links['gains']) for s in sites)
        assert all(p in (50,100,200,400,800) for p in powers)
        if study:
            assert powers == [400]*len(sites) and study['power_mw']==400 and study['channels']==4
        else:
            assert sum(powers)<=plan['budget_mw']==9600
        training=[];test_count=0
        for i, flag in enumerate(step['served']):
            strength=[links['gains'][s][i]*p for s,p in zip(sites,powers)]
            best=max(range(len(sites)),key=strength.__getitem__)
            signal=strength[best]
            other=sum(power for ch,power in enumerate(strength) if ch!=best and ch%4==best%4)
            power_db=10*math.log10(signal) if signal>0 else -300
            sinr=10*math.log10(max(signal,1e-30)/(noise+other))
            margin=min(power_db-plan['threshold'],sinr-4)
            assert abs(power_db-step['dbm'][i])<=.00501
            assert abs(sinr-step['sinr'][i])<=.00501
            assert flag==(margin>=0)
            if i not in held:training.append(margin)
            else:test_count+=flag
        train_count=sum(m>=0 for m in training)
        assert (train_count,test_count)==(step['train'],step['holdout'])
        score=train_count+sum(min(12,max(-40,m)) for m in training)/len(training)/100
        if prev is not None:
            assert score>prev[0] and step['evaluated']>prev[1]['evaluated']
            old=prev[1];tower=step['move']['tower']
            assert old['sites'][tower]==step['move']['old_site'] and old['mw'][tower]==step['move']['old_mw']
            assert all((a,b)==(c,e) for i,(a,b,c,e) in enumerate(zip(old['sites'],old['mw'],sites,powers)) if i!=tower)
        prev=(score,step)
    first,last=plan['history'][0],plan['history'][-1]
    if study:
        penalty=study['minimum_gain_pp_per_tower'];previous=None
        assert [s['count'] for s in study['counts']]==study['proposal']['counts']
        for s in study['counts']:
            a,b=plan['history'][s['baseline_step']],plan['history'][s['final_step']]
            assert len(a['sites'])==len(b['sites'])==s['count']
            assert (a['train'],a['holdout'],b['train'],b['holdout'])==(s['baseline_train'],s['baseline_holdout'],s['train'],s['holdout'])
            assert abs(s['utility']-(100*b['train']/plan['train']-penalty*s['count']))<1e-7
            if previous:
                assert abs(s['gain_pp_per_tower']-100*(s['train']-previous['train'])/plan['train']/(s['count']-previous['count']))<1e-7
            previous=s
        chosen=max(study['counts'], key=lambda r:(round(r['utility'],9),-r['count']))
        assert chosen['count']==study['selected_count']
        first,last=plan['history'][chosen['baseline_step']],plan['history'][chosen['final_step']]

    return {'city':plan['city'], 'sites':len(plan['sites']),'towers':len(last['sites']),
            'street_samples':len(plan['receivers']), 'accepted_changes_replayed':len(plan['history'])-(len(steps) if study else 1),
            'candidate_configurations_scored':plan['evaluated'],'solved_paths':plan['valid_paths'],
            'start_served':first['train']+first['holdout'], 'final_served':last['train']+last['holdout'],
            'start_held_out_served':first['holdout'],'final_held_out_served':last['holdout'],
            'held_out':plan['holdout'],'power_budget_mw':plan['budget_mw'],'final_power_mw':sum(last['mw']),
            'towers_relocated':sum(x!=y for x,y in zip(first['sites'],last['sites'])),
            'towers_retuned':sum(x!=y for x,y in zip(first['mw'],last['mw']))}


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder',type=Path)
    folder=parser.parse_args().folder
    print(json.dumps(verify(json.loads((folder/'plan.json').read_bytes()),(folder/'links.json').read_bytes()),indent=2))
