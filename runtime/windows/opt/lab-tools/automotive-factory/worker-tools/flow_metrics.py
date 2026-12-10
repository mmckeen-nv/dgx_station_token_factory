"""Pure customer-departure evidence; this module never authorizes commissioning.

Finance, source freshness, operator holds and exclusive submission remain the
caller's responsibility. A measured improvement is distinct from meeting the
continuous one-vehicle-per-15-minutes target over a full eight-hour observation.
"""
from bisect import bisect_right
from collections import defaultdict
import math

HOUR = 3600
CONTINUITY_HORIZON = 8 * HOUR
TARGET_PER_HOUR = 4
TARGET_GAP = HOUR // TARGET_PER_HOUR


def customer_flow(departures, seconds):
    """Summarize elapsed-time customer receipts, including both horizon edges.

    A window counts events in (start, end]. Checking starts at every departure
    and the horizon edges finds the exact minimum for all rolling windows; fixed
    clock-hour bins alone can conceal long gaps straddling their boundaries.
    """
    if type(seconds) is not int or seconds <= 0:
        raise ValueError('Customer-flow horizon must be a positive integer')
    events = defaultdict(int)
    for row in departures:
        if not isinstance(row, (list, tuple)) or len(row) != 2:
            raise ValueError('Customer departure must be [elapsed_second, units]')
        elapsed, units = row
        if (type(elapsed) not in (int, float) or not math.isfinite(elapsed)
                or not 0 < elapsed <= seconds or type(units) is not int or units <= 0):
            raise ValueError('Customer departure is outside the horizon or has invalid units')
        events[elapsed] += units
    times = sorted(events)
    prefix = [0]
    for elapsed in times:
        prefix.append(prefix[-1] + events[elapsed])

    def count(start, end):
        return prefix[bisect_right(times, end)] - prefix[bisect_right(times, start)]

    def rolling_min(width):
        if seconds < width:
            return None
        starts = {0, seconds - width}
        starts.update(t for t in times if t <= seconds - width)
        return min(count(start, start + width) for start in starts)

    hourly = []
    for start in range(0, seconds, HOUR):
        end = min(seconds, start + HOUR)
        units = count(start, end)
        required = TARGET_PER_HOUR * (end - start) / HOUR
        hourly.append({'start_s': start, 'end_s': end, 'customer_units': units,
                       'unmet_target_units': max(0, required - units)})
    bounds = [0, *times, seconds]
    gap = max(right - left for left, right in zip(bounds, bounds[1:]))
    quarter_min, hour_min = rolling_min(TARGET_GAP), rolling_min(HOUR)
    return {
        'elapsed_sim_seconds': seconds,
        'customer_units': prefix[-1],
        'target_customer_units_per_hour': TARGET_PER_HOUR,
        'hourly': hourly,
        'unmet_hourly_target_units': sum(row['unmet_target_units'] for row in hourly),
        'maximum_no_customer_gap_s': gap,
        'minimum_rolling_15m_customer_units': quarter_min,
        'minimum_rolling_hour_customer_units': hour_min,
        'continuous_target_met': (seconds >= CONTINUITY_HORIZON
                                  and quarter_min >= 1 and hour_min >= TARGET_PER_HOUR),
        'boundary_rule': 'Receipts in (start,end]; waiting from capture to first receipt and from last receipt to horizon counts.',
    }


def evaluate_improvement(summary):
    """Preserve strict volume gains; also recognize non-regressing flow gains.

    The new alternative requires at least eight matched hours, no loss of either
    customer or total shipments, no worse fixed-hour deficit, maximum gap or
    worst rolling-hour count, and a strict improvement in deficit or gap.
    """
    counts = ('baseline_customer_units', 'candidate_customer_units',
              'baseline_units', 'candidate_units')
    if any(type(summary.get(key)) is not int or summary[key] < 0 for key in counts):
        raise ValueError('Matched shipment counts must be nonnegative integers')
    if any(summary[prefix + '_customer_units'] > summary[prefix + '_units']
           for prefix in ('baseline', 'candidate')):
        raise ValueError('Customer count exceeds total shipments')
    result = {'improved': False, 'criterion': 'held_no_measured_flow_gain',
              'continuity_horizon_required_s': CONTINUITY_HORIZON}
    traces = summary.get('customer_departures')
    if isinstance(traces, dict) and {'baseline', 'candidate'} <= traces.keys():
        for name in ('baseline', 'candidate'):
            flow = customer_flow(traces[name], summary['elapsed_sim_seconds'])
            if flow['customer_units'] != summary[name + '_customer_units']:
                raise ValueError('Customer departure trace does not reconcile with ' + name + ' count')
            result[name + '_flow'] = flow

    # Keep the previously accepted strictly-higher customer AND total volume
    # branch unchanged. The new branch adds continuity, not a hidden cost policy.
    if (summary['candidate_customer_units'] > summary['baseline_customer_units']
            and summary['candidate_units'] > summary['baseline_units']):
        result.update(improved=True, criterion='higher_customer_and_total_shipments')
        return result
    if (summary['candidate_customer_units'] < summary['baseline_customer_units']
            or summary['candidate_units'] < summary['baseline_units']):
        result['criterion'] = 'held_customer_or_total_regression'
        return result
    if summary.get('elapsed_sim_seconds', 0) < CONTINUITY_HORIZON:
        result['criterion'] = 'held_short_continuity_horizon'
        return result
    if 'baseline_flow' not in result:
        result['criterion'] = 'held_no_continuity_evidence'
        return result
    before, after = result['baseline_flow'], result['candidate_flow']
    deficit, gap = 'unmet_hourly_target_units', 'maximum_no_customer_gap_s'
    rolling = 'minimum_rolling_hour_customer_units'
    if (after[deficit] <= before[deficit] and after[gap] <= before[gap]
            and after[rolling] >= before[rolling]
            and (after[deficit] < before[deficit] or after[gap] < before[gap])):
        result.update(improved=True, criterion='improved_customer_flow')
    return result
