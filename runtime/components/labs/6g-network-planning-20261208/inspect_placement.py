"""Summarize candidate geography and single-radio link budgets on training blocks."""
import json
from pathlib import Path
import sys

import numpy as np
from placement_study import MW, THRESHOLD, split_streets

if __name__ == '__main__':
    data = json.loads(Path(sys.argv[1]).read_bytes())
    train = split_streets(data['receivers'],data['bounds'])
    strength = np.asarray(data['gains'])[:,train]*MW
    sites = [dict(id=i,east_m=round(x),north_m=round(y),
                  training_receivers_above_power_floor=int((strength[i]>=10**(THRESHOLD/10)).sum()))
             for i,(x,y,z) in enumerate(data['sites'])]
    print(json.dumps(dict(city=data['city'],training_streets=int(train.sum()),sites=sites,
                          note='Single-radio power-floor counts exclude co-channel interference; optimize tests all active radios.')))
