"""Reproducible market scenarios in simulated calendar days. No external market feed."""
import hashlib

DAY = 86400
SEASON = (0.94, 1.06, 1.10, 0.90)
REGIMES = (('Soft demand', 0.80), ('Steady demand', 1.00),
           ('Fleet buying', 1.22), ('Strong demand', 1.12), ('Inventory correction', 0.88))


def update(state, plan):
    now = state['time']
    market = state.setdefault('market', {'base_per_shift': plan['orders_per_shift'],
                                         'next_review': now, 'period': 0})
    while now >= market['next_review']:
        period = market['period']
        draw = hashlib.sha256(f"{state['seed']}:auto-market:{period}".encode()).digest()
        previous = market.get('regime')
        choices = [r for r in REGIMES if r[0] != previous]
        label, factor = choices[draw[0] % len(choices)]
        start = market['next_review']
        market.update(regime=label, market_factor=factor, changed_at=start,
                      next_review=start + (14 + draw[1] % 29) * DAY, period=period + 1)
    quarter = int(now // (91 * DAY)) % 4
    factor = market['market_factor'] * SEASON[quarter]
    market.update(season=quarter + 1, multiplier=factor,
                  effective_orders_per_shift=market['base_per_shift'] * state['controls']['demand'] / 100 * factor)
    return market
