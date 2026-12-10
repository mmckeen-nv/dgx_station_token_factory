"""Compare continuously transmitting networks using frozen, ray-traced street links."""
import argparse
import fcntl
import hashlib
import json
from pathlib import Path

import numpy as np

from plan_network import NOISE_MW, evaluate, objective, write_atomic

ROOT = Path(__file__).resolve().parent
MW = 400
THRESHOLD = -85


def split_streets(receivers, bounds):
    """Hold out entire 100 m blocks using only map coordinates."""
    b = np.floor((np.asarray(receivers)[:, :2] - np.asarray(bounds[:2])) / 100).astype(int)
    holdout = ((3*b[:, 0] + b[:, 1]) % 5 == 0)
    if min(holdout.sum(), (~holdout).sum()) < 10:
        raise ValueError('Insufficient street coverage for block holdout')
    return ~holdout


def spec(config, nsites):
    keys = {'hypothesis', 'counts', 'sweeps', 'order_seed', 'minimum_gain_pp_per_tower', 'site_pool', 'first_moves', 'justification'}
    unknown = set(config) - keys
    if unknown:
        raise ValueError('Unsupported proposal fields: ' + ', '.join(sorted(unknown)))
    required = {'counts','hypothesis','order_seed','minimum_gain_pp_per_tower','sweeps'}
    if missing := required - set(config):
        raise ValueError('Missing required proposal fields: ' + ', '.join(sorted(missing)))
    if 'justification' in config and not isinstance(config['justification'],str):
        raise ValueError('Write the optional justification as a string')
    counts = config['counts']
    if (not isinstance(counts, list) or not 3 <= len(counts) <= 10 or
        any(type(n) is not int or not 1 <= n <= nsites for n in counts) or sorted(set(counts)) != counts or 24 not in counts or min(counts)>=24 or max(counts)<=24):
        raise ValueError('Use 3–10 distinct increasing fleet sizes, including 24, a smaller count and a larger count, up to the traced candidate-site total')
    if len(config['hypothesis'].strip()) < 15:
        raise ValueError('Describe your engineering hypothesis before running the comparison')
    sweeps, seed, penalty = config['sweeps'], config['order_seed'], config['minimum_gain_pp_per_tower']
    if type(sweeps) is not int or not 1 <= sweeps <= 8 or type(seed) is not int or not 0 <= seed < 2**32:
        raise ValueError('Use 1–8 sweeps and an unsigned 32-bit search order seed')
    if not 0 < float(penalty) <= 10:
        raise ValueError('Specify a marginal target between 0 and 10 training coverage points per tower')
    pool = config.get('site_pool', list(range(nsites)))
    if len(set(pool)) != len(pool) or any(type(i) is not int or not 0 <= i < nsites for i in pool):
        raise ValueError('Site pool must contain distinct valid zero-based site IDs')
    for m in config.get('first_moves', []):
        if set(m) != {'count','tower','site'} or m['count'] not in counts or any(type(v) is not int for v in m.values()) or not 0 <= m['tower'] < m['count'] or m['site'] not in pool:
            raise ValueError('A proposed move must identify fleet count, zero-based tower and permitted site')
    return counts, np.array(pool, dtype=int), sweeps, seed, float(penalty)


def place(train_gains, config):
    counts, pool, sweeps, seed, penalty = spec(config,len(train_gains))
    frozen, studies, tested = [], [], 0
    for n in counts:
        rng = np.random.default_rng(seed)
        sites = np.arange(n)
        powers = np.full(n, MW)
        def score():
            return float(objective(evaluate(train_gains, sites, powers, THRESHOLD)[0]))
        def record(move):
            frozen.append((sites.copy(), move, tested))
        record(None)
        start = len(frozen)-1
        value = score()
        for m in config.get('first_moves', []):
            if m['count'] != n or m['site'] in sites:
                continue
            tower, new = m['tower'], m['site']
            old = int(sites[tower]); sites[tower] = new
            candidate = score(); tested += 1
            if candidate > value + 1e-9:
                value = candidate
                record(dict(tower=tower,old_site=old,old_mw=MW,sweep=0))
            else:
                sites[tower] = old
        for sweep in range(sweeps):
            changed = False
            for it in rng.permutation(n):
                tower = int(it); old = int(sites[tower]); best_site, best = old, value
                for sid in np.setdiff1d(pool, sites):
                    sites[tower] = sid
                    trial = score(); tested += 1
                    if trial > best + 1e-9:
                        best_site, best = int(sid), trial
                sites[tower] = best_site
                if best_site != old:
                    value = best; changed = True
                    record(dict(tower=tower,old_site=old,old_mw=MW,sweep=sweep+1))
            if not changed:
                break
        margin = evaluate(train_gains,sites,powers,THRESHOLD)[0]
        served = float(np.mean(margin >= 0)*100)
        studies.append(dict(count=n,baseline_step=start,final_step=len(frozen)-1,
                            train_percent=served,utility=served-penalty*n))
    chosen = max(studies, key=lambda s:(round(s['utility'],9), -s['count']))
    return frozen, studies, chosen['count'], tested


def build(data,config,links_sha):
    gains = np.asarray(data['gains'], dtype=float)
    if gains.shape != (len(data['sites']),len(data['receivers'])) or not np.isfinite(gains).all() or (gains<0).any():
        raise ValueError('Invalid traced site-to-street gain matrix')
    training = split_streets(data['receivers'],data['bounds'])
    frozen, studies, chosen, tested = place(gains[:,training],config)
    history = []
    for sites, move, evaluations in frozen:
        n = len(sites)
        margin, power, sinr = evaluate(gains,sites,np.full(n,MW),THRESHOLD)
        history.append(dict(move=move, count=n, sites=sites.tolist(), mw=[MW]*n, evaluated=evaluations,
                            train=int((margin[training]>=0).sum()),holdout=int((margin[~training]>=0).sum()),
                            served=(margin>=0).tolist(),margin=np.round(np.clip(margin,-120,100),2).tolist(),
                            dbm=np.round(power,2).tolist(),sinr=np.round(sinr,2).tolist()))
    prev = None
    for s in studies:
        first, last = history[s['baseline_step']], history[s['final_step']]
        s.update(baseline_train=first['train'],baseline_holdout=first['holdout'],train=last['train'],holdout=last['holdout'],
                 gain_pp_per_tower=None if prev is None else (s['train_percent']-prev['train_percent'])/(s['count']-prev['count']))
        prev = s
    return dict(history=history,threshold=THRESHOLD,train=int(training.sum()),holdout=int((~training).sum()),
                valid_paths=int(np.sum(data['paths'])), noise_mw=NOISE_MW, evaluated=tested,
                budget_mw=MW*chosen,links_sha256=links_sha,
                placement_study=dict(power_mw=MW,channels=4,holdout_indices=np.flatnonzero(~training).tolist(),
                    selected_count=chosen,counts=studies,proposal=config,hypothesis=config['hypothesis'],
                    minimum_gain_pp_per_tower=config['minimum_gain_pp_per_tower'],
                    selection_rule='maximize training service percentage minus cost in percentage points per deployed tower; ties select the smaller fleet',
                    protocol='Fixed radio identity, constant transmit power and channel 1+(radio index modulo 4), continuous downlink. Each count compares against the same number of always-on towers in trace order: the original 24 occupy the southwest commissioning district; further radios use the next distinct dispersed candidate sites. Density comparisons change total radiated power.'))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('links',type=Path);p.add_argument('city',type=Path);p.add_argument('out',type=Path);p.add_argument('proposal',type=Path)
    args = p.parse_args()
    raw = args.links.read_bytes(); data=json.loads(raw); city_raw=args.city.read_bytes()
    if hashlib.sha256(city_raw).hexdigest() != data['city_sha256']:
        raise ValueError('Trace and city geometry differ')
    city=json.loads(city_raw); proposal_raw=args.proposal.read_bytes(); config=json.loads(proposal_raw)
    plan=build(data,config,hashlib.sha256(raw).hexdigest())
    plan['placement_study']['proposal_sha256']=hashlib.sha256(proposal_raw).hexdigest()
    plan.update({k:v for k,v in data.items() if k not in ('gains','paths')})
    plan.update(roads=[[[round(x,1),round(y,1)] for x,y,*_ in r['points_m']] for r in city['roads']],
                buildings=[[[[round(x,1),round(y,1)] for x,y in ring] for ring in [b['footprint'],*b.get('holes',[])]] for b in city['buildings']])
    from network_view import publish
    args.out.mkdir(parents=True,exist_ok=True)
    with (args.out/'.advance.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        write_atomic(args.out/'links.json',raw)
        publish(plan,args.out,args.links.parent)
    print(json.dumps({k:plan['placement_study'][k] for k in ('selected_count','counts','proposal_sha256')},indent=2))


if __name__ == '__main__':
    main()
