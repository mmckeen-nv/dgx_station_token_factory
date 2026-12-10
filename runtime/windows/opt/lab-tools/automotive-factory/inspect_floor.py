"""Inspect the same read-only telemetry feed the native factory window uses."""
import argparse
import json
import time
import urllib.request


def describe(state, node=None):
    floor = state['floor']
    hall = {name: b.get('name', b['id']) for b in floor.get('buildings', []) for name in b['stations']}
    nodes = {n['id']: n for n in state['network']['nodes']}
    tiles = {t['id']: t for t in floor['tiles']}
    if node and node not in tiles:
        raise ValueError(f'Unknown station {node!r}. Run without a station to list placements.')
    overview = {
        'layout': state['layout'], 'sim_seconds': state['time'], 'paused': state.get('paused'),
        'snapshot_age_seconds': round(max(0, time.time() - state['desktop_snapshot_at']), 1),
        'grid': [floor['width'],floor['height']], 'metres_per_tile': floor['tile_m'],
        'origin': 'northwest (0,0); +x east, +y south; zero-based coordinates',
        'placements': [],
    }
    for key, tile in tiles.items():
        if node and node != key:
            continue
        w,h = tile['w'],tile['h']
        angle = tile.get('rotation',0)
        if angle in (90,270):
            w,h = h,w
        overview['placements'].append(dict(id=key, name=nodes[key].get('name'), hall=hall.get(key),
            xy=[tile['x'],tile['y']], rotated_size=[w,h], rotation=angle,
            clearance=tile.get('clearance',0), ports=tile['ports']))
    if node:
        overview['on_hand'] = state['stock'].get(node,{})
        overview['active_jobs'] = [j for j in state['jobs'] if j['node']==node]
        overview['links'] = [{k:r[k] for k in ('from','to','item')} | {
            'start':r['cells'][0], 'end':r['cells'][-1], 'travel_tiles':len(r['cells'])-1
        } for r in floor['routes'] if node in (r['from'],r['to'])]
    return overview


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('station',nargs='?')
    args = parser.parse_args()
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(
            'http://__DGX_LOOPBACK__:8765/api/factory-live',timeout=10) as response:
        report=describe(json.load(response),args.station)
    print(json.dumps(report,separators=(',',':')))
