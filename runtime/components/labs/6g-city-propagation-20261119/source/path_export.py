"""Bounded presentation export; aggregate physics always uses every solved path."""
import math
import numpy as np

NAMES = {1: 'reflection', 2: 'diffuse_reflection', 4: 'refraction', 8: 'diffraction', 16: 'sensing'}

def balanced_quotas(counts, budget):
    """Round-robin capacity sharing, with deterministic receiver-order remainders."""
    quotas = [0] * len(counts)
    remaining = min(budget, sum(counts))
    active = [i for i, count in enumerate(counts) if count]
    while remaining and active:
        step = max(1, remaining // len(active))
        for i in active:
            amount = min(step, counts[i] - quotas[i], remaining)
            quotas[i] += amount
            remaining -= amount
            if not remaining:
                break
        active = [i for i in active if quotas[i] < counts[i]]
    return quotas

def export_paths(cfg, ar, ai, valid, tau, vertices, interactions, quotas=None):
    # Float64 accumulation avoids losing weak contributions to a large path sum.
    power = ar.astype(np.float64) ** 2 + ai.astype(np.float64) ** 2
    mask = valid & np.isfinite(power) & (power > 0)
    counts = [int(np.count_nonzero(row)) for row in mask]
    budget = cfg.get('visualization', {}).get('max_paths_total', 20000)
    quotas = balanced_quotas(counts, budget) if quotas is None else [min(count, quota) for count, quota in zip(counts, quotas)]
    txs = cfg['transmitters']
    tx_mw = np.asarray([10 ** (tx['power_dbm'] / 10) for tx in txs])
    receivers = []
    depth_histogram = {}
    interaction_histogram = {}
    for ri, rx in enumerate(cfg['receivers']):
        links = []
        for ti, tx in enumerate(txs):
            gains = power[ri, ti, mask[ri, ti]]
            gain = float(np.sum(gains, dtype=np.float64))
            links.append({'tx_id': tx['id'], 'path_count': int(gains.size),
                          'power_gain_linear': gain,
                          'received_power_dbm': tx['power_dbm'] + 10 * math.log10(gain) if gain else None,
                          'path_loss_db': -10 * math.log10(gain) if gain else None})
        # Strongest received-power paths within a fair per-receiver quota.
        # Tie ordering follows transmitter then native path index, deterministically.
        flat = np.flatnonzero(mask[ri])
        ti, pi = np.unravel_index(flat, mask[ri].shape)
        received_mw = power[ri, ti, pi] * tx_mw[ti]
        selected = np.argsort(-received_mw, kind='stable')[:quotas[ri]]
        kinds = interactions[:, ri, ti, pi]
        depths, frequencies = np.unique(np.count_nonzero(kinds, axis=0), return_counts=True)
        for depth, count in zip(depths, frequencies):
            key = str(int(depth))
            depth_histogram[key] = depth_histogram.get(key, 0) + int(count)
        codes, frequencies = np.unique(kinds[kinds != 0], return_counts=True)
        for code, count in zip(codes, frequencies):
            key = NAMES.get(int(code), 'unknown:' + str(int(code)))
            interaction_histogram[key] = interaction_histogram.get(key, 0) + int(count)
        rays = []
        for selected_index in selected:
            t, p = int(ti[selected_index]), int(pi[selected_index])
            points = [txs[t]['position_m']]
            types = []
            for depth in range(vertices.shape[0]):
                kind = int(interactions[depth, ri, t, p])
                if kind:
                    point = vertices[depth, ri, t, p].astype(float).tolist()
                    if not all(math.isfinite(x) for x in point):
                        raise RuntimeError('Nonfinite ray geometry')
                    points.append(point)
                    types.append(NAMES.get(kind, 'unknown:' + str(kind)))
            points.append(rx['position_m'])
            gain = float(power[ri, t, p])
            rays.append({'tx_id': txs[t]['id'], 'vertices_m': points,
                         'interaction_types': types, 'delay_s': float(tau[ri, t, p]),
                         'power_gain_linear': gain, 'loss_db': -10 * math.log10(gain)})
        available = [link for link in links if link['received_power_dbm'] is not None]
        best = max(available, key=lambda link: link['received_power_dbm']) if available else None
        receivers.append({'id': rx['id'], 'position_m': rx['position_m'],
                          'received_power_dbm': best['received_power_dbm'] if best else None,
                          'path_loss_db': best['path_loss_db'] if best else None,
                          'serving_tx_id': best['tx_id'] if best else None,
                          'links': links, 'paths': rays,
                          'computed_path_count': counts[ri], 'exported_path_count': len(rays)})
    visualization = {'computed_path_count': sum(counts), 'exported_path_count': sum(quotas),
                     'max_paths_total': budget, 'is_subset': sum(quotas) < sum(counts),
                     'selection_method': 'Receiver-balanced quotas; strongest received-power paths within each receiver; transmitter/path-index tie order.',
                     'aggregate_power_scope': 'All valid finite positive computed paths; display selection never changes link powers or counts.'}
    return receivers, visualization, depth_histogram, interaction_histogram
