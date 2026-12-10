"""Host-owned admission and operating rules for the mixed-model company."""
import json
from pathlib import Path

import costs
import factory_market
import station_capital
import treasury
import workforce


def enable(plan, state, opening_plan=None, *, founding=False):
    if state.get('enterprise_version'):
        return
    opening = None if founding else opening_plan or plan
    state['storage_anchor'] = station_capital.storage_anchor(opening) if opening else {}
    if founding:
        station_capital.validate_storage(None, plan, {})
    state['supplier_prices'] = {k: row['unit_cost'] for k, row in plan['raw_materials'].items()}
    costs.prepare(plan,state)
    state['opening_station_value'] = station_capital.installed_value(opening) if opening else 0
    treasury.prepare(state, state['opening_station_value'])
    quote = station_capital.quote_layout(opening, plan)
    treasury.commission(state, plan, quote['total_usd'])
    state['last_capital_quote'] = {**quote, 'at': state['time'], 'opening': True}
    state['enterprise_version'] = 1
    factory_market.update(state, plan)


def opening_basis(state):
    """A migration receipt applies only to the identified ongoing plant."""
    file = Path(__file__).with_name('enterprise-opening.json')
    if file.is_file():
        receipt = json.loads(file.read_bytes())
        if (state.get('seed') == receipt['seed'] and state['time'] >= receipt['observed_at']
                and state.get('cost_ledger',{}).get('started_at') == receipt['ledger_started_at']
                and state['business']['sequence'] >= receipt['sequence']):
            return receipt['plan']
    return None


def quote_candidate(state, plan):
    old = state['plan']
    station_capital.validate_storage(old, plan, state['storage_anchor'])
    for node in plan['network']['nodes']:
        held = sum(state['stock'].get(node['id'], {}).values())
        if node['buffer'] < held:
            raise ValueError(f"{node['id']} still holds {held} units; drain stock before reducing capacity")
    for item, price in state['supplier_prices'].items():
        if item not in plan['raw_materials'] or plan['raw_materials'][item]['unit_cost'] != price:
            raise ValueError(f'Existing supplier price fixed for {item}')
    if plan['orders_per_shift'] != state['market']['base_per_shift']:
        raise ValueError('Market sets base customer demand independently of the factory plan')
    for recipe in plan['network']['recipes']:
        if not any(plan['resources'][pool].get('human') for pool in recipe.get('resources', {})):
            raise ValueError(f"Production recipe {recipe['id']} requires a staffed pool")
    workforce.validate(plan)
    return station_capital.quote_layout(old, plan)
