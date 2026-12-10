"""Score a new site/power search order and keep the best training-set deployment."""
import argparse
import fcntl
import hashlib
import json
from pathlib import Path
import time

from network_view import publish
import numpy as np

from plan_network import evaluate, optimize, objective


def training_score(plan, training_gains):
    row = plan['history'][-1]
    margin, _, _ = evaluate(training_gains, row['sites'], row['mw'], plan['threshold'])
    return objective(margin)


def advance(folder, seed):
    with (folder/'.advance.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        incumbent=json.loads((folder/'plan.json').read_bytes())
        if incumbent.get('placement_study'):
            raise ValueError('This deployment fixes power and channels. Use plan-network placement with a new proposal.')
        raw=(folder/'links.json').read_bytes()
        if hashlib.sha256(raw).hexdigest()!=incumbent['links_sha256']:
            raise ValueError('Saved network and geometry links differ')
        rounds=incumbent.get('rounds',[])
        number=rounds[-1]['round']+1 if rounds else 1
        tested = set(incumbent.get('tested_order_seeds', [r['seed'] for r in rounds]))
        initial_seed = incumbent.get('initial_order_seed', incumbent.get('order_seed'))
        tested.update(s for s in (initial_seed, incumbent.get('order_seed')) if s is not None)
        if seed is None:
            seed=number
            while seed in tested:
                seed += 1
        if seed<0 or seed in tested:
            raise ValueError('Choose a new nonnegative search-order seed')
        data = json.loads(raw)
        gains = np.asarray(data['gains'])
        training_gains = gains[:, np.arange(gains.shape[1]) % 5 != 0]
        challenger=optimize(data,incumbent['threshold'],incumbent['max_sweeps'],seed)
        improved=bool(training_score(challenger,training_gains)>training_score(incumbent,training_gains))
        best=incumbent.copy()
        best['initial_order_seed'] = initial_seed
        best['tested_order_seeds'] = sorted(tested | {seed})
        if improved:
            best.update(challenger)
            best['order_seed']=seed
        trial=challenger['history'][-1]
        receipt={'round':number,'seed':seed,'evaluated':challenger['evaluated'],'selected':improved,
                 'train':trial['train'],'holdout':trial['holdout'],'mw':sum(trial['mw']),
                 'at':int(time.time())}
        best['rounds']=(rounds+[receipt])[-32:]
        best['total_evaluated']=incumbent.get('total_evaluated',incumbent['evaluated'])+challenger['evaluated']
        publish(best,folder)
        return receipt


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output',type=Path)
    parser.add_argument('--order-seed',type=int)
    args=parser.parse_args()
    print(json.dumps(advance(args.output,args.order_seed)))
