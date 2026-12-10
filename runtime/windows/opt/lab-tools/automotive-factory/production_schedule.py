"""Dispatch the mixed-model assembly line against customer promises and dealer stock."""
from collections import Counter, defaultdict, deque

from business import COLORS, MODELS, sku

DAY = 86400
FINAL_STAGES = {'marriage', 'final_assembly', 'fluids_calibration', 'end_of_line_test', 'final_inspection'}


def pre_marriage_demand(plan):
    """Map upstream work to its downstream vehicle demand using recipes.

    SKU labels originate only at explicitly identified marriage recipes. Walk
    backward through recipe outputs to inputs, never across final assembly or
    testing. Shared materials inherit the union of supported vehicle variants;
    a variant recipe retains its own output's demand rather than its shared raw
    inputs' union. Unknown/non-vehicle work remains unrestricted.
    """
    recipes = plan['network']['recipes']
    upstream = defaultdict(set)
    material_skus = defaultdict(set)
    pending = deque()
    for recipe in recipes:
        if (recipe.get('process_stage') == 'marriage'
                and recipe.get('vehicle_model') in MODELS
                and recipe.get('paint_color') in COLORS):
            key = sku(recipe['vehicle_model'], recipe['paint_color'])
            for item in recipe['input']:
                if key not in material_skus[item]:
                    material_skus[item].add(key)
                    pending.append(item)
        elif recipe.get('process_stage') not in FINAL_STAGES:
            for item in recipe['output']:
                upstream[item].update(recipe['input'])
    while pending:
        item = pending.popleft()
        for parent in upstream[item]:
            extra = material_skus[item] - material_skus[parent]
            if extra:
                material_skus[parent].update(extra)
                pending.append(parent)

    recipe_skus = []
    consumers = defaultdict(list)
    for recipe in recipes:
        required = set()
        if recipe.get('process_stage') not in FINAL_STAGES:
            for item in recipe['output']:
                required.update(material_skus[item])
        recipe_skus.append(frozenset(required))
        # A mixed-use input must remain available for unrestricted work or
        # already committed final WIP. Marriage has its separate allocation gate.
        for item in recipe['input']:
            consumers[recipe['node'], item].append(required)
    admission_skus = {
        key: frozenset().union(*requirements)
        for key, requirements in consumers.items()
        if requirements and all(requirements)
    }
    return recipe_skus, admission_skus


def policy(plan):
    value = plan.get('production_policy', {})
    if not isinstance(value, dict) or set(value) - {'stock_per_sku', 'priority_days'}:
        raise ValueError('production_policy accepts stock_per_sku and priority_days')
    stock = value.get('stock_per_sku', 2)
    priority = value.get('priority_days', 7)
    if type(stock) is not int or not 0 <= stock <= 100 or type(priority) is not int or not 1 <= priority <= 21:
        raise ValueError('Choose a stock target of 0–100 per SKU and a priority window of 1–21 days')
    return stock, priority


def allocations(plan, state):
    stock_target, priority_days = policy(plan)
    orders = Counter()
    due = {}
    for row in state['business']['open_orders']:
        if row['remaining'] > 0:
            key = row['sku']
            orders[key] += row['remaining']
            due[key] = min(row['due'], due.get(key, row['due']))
    final_items = {}
    for recipe in plan['network']['recipes']:
        if recipe.get('process_stage') in FINAL_STAGES and recipe.get('paint_color') in COLORS:
            key = sku(recipe['vehicle_model'], recipe['paint_color'])
            for item, qty in recipe['output'].items():
                if qty > recipe['input'].get(item, 0):
                    final_items[item] = key
    committed = Counter()
    def count(items):
        for item, quantity in items.items():
            if quantity and item in final_items:
                committed[final_items[item]] += quantity
    for bins in state['stock'].values():
        count(bins)
    for job in state['jobs'].values():
        count(job['output'])
    for trip in state['transit']:
        count({trip['item']: trip['qty']})
    return {sku(model,color): {'customer': max(0,orders[sku(model,color)]-committed[sku(model,color)]),
                               'free': max(0,orders[sku(model,color)]+stock_target-committed[sku(model,color)]),
                               'due':due.get(sku(model,color)), 'priority_days':priority_days}
            for model in MODELS for color in COLORS}


def job_key(recipe):
    if recipe.get('process_stage') in FINAL_STAGES and recipe.get('paint_color') in COLORS:
        return sku(recipe['vehicle_model'],recipe['paint_color'])
    return None


def priority(recipe, key, slots, now):
    if key is None:
        return (1,0)
    row = slots[key]
    due = row['due']
    if due is None or (recipe['process_stage']=='marriage' and not row['customer']):
        return (2,0)
    # A due-day bucket leaves same-day variants and successive process stages fair.
    return (0 if due-now <= row['priority_days']*DAY else 1, due//DAY)
