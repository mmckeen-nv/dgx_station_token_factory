"""Coordinate search over actual traced gains, under a fixed fleet and RF budget."""
import argparse
import fcntl
import hashlib
import json
from pathlib import Path
import os
import tempfile

import numpy as np

COUNT = 24
POWERS = (50, 100, 200, 400, 800)
BUDGET_MW = 24 * 400
NOISE_MW = 10 ** ((-174 + 10*np.log10(20e6) + 7) / 10)


def quality(signal, interference, threshold):
    power = 10*np.log10(np.maximum(signal, 1e-30))
    sinr = 10*np.log10(np.maximum(signal, 1e-30)/(NOISE_MW + np.maximum(interference, 0)))
    margin = np.minimum(power-threshold, sinr-4)
    return margin, power, sinr


def evaluate(gains, positions, powers, threshold):
    links = gains[positions] * np.asarray(powers)[:, None]
    serving = links.argmax(axis=0)
    ix = np.arange(links.shape[1])
    strongest = links[serving, ix]
    reuse = np.array([links[group::4].sum(axis=0) for group in range(4)])
    return quality(strongest, reuse[serving%4, ix]-strongest, threshold)


def objective(margin):
    # Prioritize served count; bounded link margin breaks ties.
    return (margin >= 0).sum(axis=-1) + np.clip(margin, -40, 12).mean(axis=-1)/100


def optimize(data, threshold, sweeps, order_seed=None):
    gains = np.asarray(data['gains'])
    train = np.arange(gains.shape[1])%5 != 0
    positions = np.arange(COUNT)
    powers = np.resize([800,400,200,200], COUNT)
    history = []
    tried = 0
    rng = np.random.default_rng(order_seed) if order_seed is not None else None
    def record(move):
        margin, dbm, sinr = evaluate(gains, positions, powers, threshold)
        history.append(dict(move=move, sites=positions.tolist(), mw=powers.tolist(), evaluated=tried,
                            train=int(np.sum(margin[train]>=0)), holdout=int(np.sum(margin[~train]>=0)),
                            served=(margin>=0).tolist(), margin=np.round(np.clip(margin,-120,100),2).tolist(),
                            dbm=np.round(dbm,2).tolist(), sinr=np.round(sinr,2).tolist()))
    record(None)
    gt = gains[:,train]
    for sweep in range(sweeps):
        before = len(history)
        order = rng.permutation(COUNT).tolist() if rng else range(COUNT)
        for tower in order:
            # Every alternative competes with the other 23 fixed towers.
            links = gt[positions] * powers[:,None]
            links[tower] = 0
            other = links.argmax(axis=0)
            columns = np.arange(gt.shape[1])
            other_signal = links[other,columns]
            totals = np.array([links[group::4].sum(axis=0) for group in range(4)])
            other_interference = totals[other%4,columns] - other_signal
            free = np.setdiff1d(np.arange(len(gains)), np.delete(positions,tower))
            best = float(objective(evaluate(gt,positions,powers,threshold)[0]))
            winner = None
            for mw in POWERS:
                if powers.sum()-powers[tower]+mw > BUDGET_MW:
                    continue
                signal = gt[free] * mw
                wins = (signal > other_signal) | ((signal == other_signal) & (tower < other))
                interference = np.where(wins, totals[tower%4], other_interference + signal*(other%4==tower%4))
                margins,_,_ = quality(np.maximum(other_signal,signal), interference,threshold)
                scores = objective(margins)
                tried += len(scores)
                choice = int(scores.argmax())
                if scores[choice] > best + 1e-9:
                    best, winner = float(scores[choice]), (int(free[choice]), mw)
            if winner:
                old_site, old_power = int(positions[tower]), int(powers[tower])
                positions[tower], powers[tower] = winner
                record(dict(tower=tower, old_site=old_site, old_mw=old_power, sweep=sweep+1))
        if len(history) == before:
            break
    return dict(history=history, evaluated=tried, threshold=threshold, noise_mw=NOISE_MW,
                budget_mw=BUDGET_MW, train=int(train.sum()), holdout=int((~train).sum()))


def write_atomic(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(data)
        os.fchmod(f.fileno(),0o644)
    os.replace(f.name,path)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('links',type=Path)
    p.add_argument('city',type=Path)
    p.add_argument('out',type=Path)
    p.add_argument('--threshold',type=float,default=-85,choices=range(-105,-64),metavar='DBM')
    p.add_argument('--sweeps',type=int,default=5,choices=range(1,13))
    p.add_argument('--order-seed',type=int,help='Randomize tower search order for a reproducible challenger on the identical link matrix')
    args = p.parse_args()
    raw = args.links.read_bytes()
    data = json.loads(raw)
    city_raw = args.city.read_bytes()
    if hashlib.sha256(city_raw).hexdigest()!=data['city_sha256']:
        raise ValueError('City geometry differs from the traced scene')
    city = json.loads(city_raw)
    plan = optimize(data,args.threshold,args.sweeps,args.order_seed)
    plan['order_seed']=args.order_seed
    plan['max_sweeps']=args.sweeps
    plan.update({k:v for k,v in data.items() if k not in ('gains','paths')})
    plan.update(valid_paths=int(np.sum(data['paths'])),links_sha256=hashlib.sha256(raw).hexdigest(),
                roads=[[[round(x,1),round(y,1)] for x,y,*_ in road['points_m']] for road in city['roads']],
                buildings=[[[[round(x,1),round(y,1)] for x,y in ring] for ring in [b['footprint'],*b.get('holes',[])]] for b in city['buildings']])
    from network_view import publish
    args.out.mkdir(parents=True,exist_ok=True)
    with (args.out/'.advance.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        saved = args.out/'plan.json'
        if saved.exists():
            previous = json.loads(saved.read_bytes())
            initial_seed = previous.get('initial_order_seed', previous.get('order_seed'))
            if (previous['links_sha256'], previous['threshold'], previous['max_sweeps'], initial_seed) != (
                    plan['links_sha256'], args.threshold, args.sweeps, args.order_seed):
                raise ValueError('Use a separate directory for a different study, or use advance for a challenger')
            plan = previous
        write_atomic(args.out/'links.json',raw)
        publish(plan, args.out, args.links.parent)
    print(json.dumps({k:plan[k] for k in ('city','evaluated','train','holdout','valid_paths')}))
    for step in (plan['history'][0],plan['history'][-1]):
        print(f"train {step['train']}/{plan['train']} · holdout {step['holdout']}/{plan['holdout']} · {sum(step['mw'])} mW")


if __name__ == '__main__':
    main()
