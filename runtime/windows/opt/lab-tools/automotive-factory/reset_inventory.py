"""Operator inventory reset. Run only while the factory controller is stopped."""
import copy
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path


def reset_inventory(state, timestamp):
    result = copy.deepcopy(state)
    removed = Counter()
    for inventory in state['stock'].values():
        removed.update(inventory)
    for trip in state['transit']:
        removed[trip['item']] += trip['qty']
    record = {
        'kind': 'operator_inventory_reset', 'at': timestamp,
        'sim_time': state['time'], 'previous_revision': state['revision'],
        'revision': state['revision'] + 1, 'layout': state['layout'],
        'removed_items': dict(removed), 'removed_units': sum(removed.values()),
        'cancelled_jobs': copy.deepcopy(state['jobs']),
        'cash_refund': 0, 'purchase_orders_preserved': True,
        'reason': 'Operator requested empty inventory and WIP for a fresh worker reassessment.',
    }
    for item, quantity in removed.items():
        result['scrapped'][item] = result['scrapped'].get(item, 0) + quantity
    result['stock'] = {node: {} for node in state['stock']}
    result['ready'] = {}
    result['transit'] = []
    result['jobs'] = {}
    # The engine increments cycles at start; an aborted job is not a completed cycle.
    for node in state['jobs']:
        result['cycles'][node] = max(0, result['cycles'].get(node, 0) - 1)
    result['dispatchWaiting'] = {}
    result['recentTrips'] = []
    result['recentJobs'] = []
    result['revision'] += 1
    result.setdefault('inventory_resets', []).append(record)
    return result, record


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('root', type=Path)
    args = parser.parse_args()
    root = args.root
    state = json.loads((root / 'live-state.json').read_text())
    timestamp = datetime.now(timezone.utc).isoformat()
    audit = root / 'inventory-reset-20261113'
    audit.mkdir(exist_ok=False)
    (audit / 'before.json').write_text(json.dumps(state))
    result, record = reset_inventory(state, timestamp)
    for key in ('plan', 'layout', 'time', 'treasury', 'business', 'orders', 'shipped',
                'controls', 'openPO', 'closedPO', 'received', 'consumed', 'produced'):
        assert result[key] == state[key], key
    (audit / 'receipt.json').write_text(json.dumps(record, indent=2))
    temporary = root / 'live-state.inventory-reset.tmp'
    temporary.write_text(json.dumps(result))
    temporary.replace(root / 'live-state.json')
    print(json.dumps(record))
