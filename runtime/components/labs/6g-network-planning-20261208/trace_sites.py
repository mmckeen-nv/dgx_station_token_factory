"""Build a reusable site-to-street link matrix using the installed CPU city-radio scene."""
import argparse
import hashlib
import json
from pathlib import Path
import os
import tempfile
import time

import numpy as np
import shapely
from shapely.geometry import Polygon
import city_radio as radio


def spread(points, count):
    # Farthest-point sampling preserves streets across the district.
    chosen = [0]
    distance = np.full(len(points), np.inf)
    xy = np.asarray(points)[:, :2]
    for _ in range(1, count):
        distance = np.minimum(distance, ((xy - xy[chosen[-1]]) ** 2).sum(axis=1))
        chosen.append(int(distance.argmax()))
    return np.asarray(points)[chosen]


def street_points(city, seed):
    xmin, ymin, xmax, ymax = city['bounds']
    points = set()
    for road in city['roads']:
        for a, b in zip(road['points_m'], road['points_m'][1:]):
            dx, dy = b[0] - a[0], b[1] - a[1]
            samples = max(1, int(np.ceil(np.hypot(dx, dy) / 14)))
            for i in range(samples):
                x, y = round(a[0] + dx*i/samples, 2), round(a[1] + dy*i/samples, 2)
                if xmin + 5 < x < xmax - 5 and ymin + 5 < y < ymax - 5:
                    points.add((x, y))
    points = np.array(sorted(points))
    polygons = [Polygon(b['footprint'], b.get('holes', [])) for b in city['buildings']]
    tree = shapely.STRtree(polygons)
    hits = tree.query(shapely.points(points), predicate='intersects')[0]
    points = np.delete(points, np.unique(hits), axis=0)
    np.random.default_rng(seed).shuffle(points)
    return points


def devices(city, xy, agl):
    return [radio.position_agl(city, float(x), float(y), agl) for x, y in xy]


def receiver_paths(paths, valid, power):
    # One transmitter and one antenna per device. Sionna orders reflection
    # vertices from transmitter to receiver. Position padding has interaction 0.
    nr, slots = valid.shape
    depths = np.asarray(paths.interactions)
    kinds = depths.reshape(depths.shape[0], nr, slots)
    vertices = np.asarray(paths.vertices).reshape(kinds.shape + (3,))
    delays = np.asarray(paths.tau).reshape(nr, slots)
    by_receiver = [[] for _ in range(nr)]
    for rx, slot in np.argwhere(valid):
        interactions = kinds[:, rx, slot]
        if np.any((interactions != 0) & (interactions != 1)):
            raise ValueError('Unexpected interaction in the specular-only network study')
        bounces = vertices[interactions != 0, rx, slot]
        by_receiver[rx].append(dict(gain=float(power[rx, slot]),
                                    delay_ns=float(delays[rx, slot])*1e9,
                                    bounces=bounces.tolist()))
    return by_receiver


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('city', type=Path)
    parser.add_argument('out', type=Path)
    parser.add_argument('--seed', type=int, default=17)
    parser.add_argument('--samples', type=int, default=12000)
    args = parser.parse_args()
    if not 1 <= args.samples <= 2_000_000 or not 0 <= args.seed <= 2**32-1:
        parser.error('Use 1–2,000,000 samples and an unsigned 32-bit seed')
    city = json.loads(args.city.read_bytes())
    out = args.out
    out.mkdir(parents=True, exist_ok=True)
    link_file = out/'links.json'
    existing = json.loads(link_file.read_bytes()) if link_file.is_file() else None
    city_hash = hashlib.sha256(args.city.read_bytes()).hexdigest()
    if existing and (existing['city_sha256'],existing['seed'],existing['samples_per_site']) != (city_hash,args.seed,args.samples):
        raise ValueError('Saved links belong to a different trace')
    points = street_points(city, args.seed)
    x0,y0,x1,y1 = city['bounds']
    cluster = points[(points[:,0] < x0+.30*(x1-x0)) & (points[:,1] < y0+.34*(y1-y0))]
    if len(cluster) < 24 or len(points) < 400:
        raise ValueError('Insufficient distinct outdoor street points for this network')
    cluster = spread(cluster, 24)
    distinct = np.min(np.sum((points[:,None,:] - cluster[None,:,:])**2, axis=2), axis=1) > 25**2
    sites = devices(city, np.vstack([cluster, spread(points[distinct], 48)]), 12)
    receivers = devices(city, spread(points[::-1], 320), 1.5)
    if existing:
        # Replay the released coordinates exactly, including the original ordering.
        sites, receivers = existing['sites'], existing['receivers']
    frequency = 28e9
    mats, buildings = radio.validate_city(city, frequency)
    radio.dr.set_thread_count(min(4, int(os.environ.get('CITY_RADIO_THREADS', '2'))))
    config = {'frequency_hz':frequency,'transmitters':[{'position_m':sites[0],'power_dbm':0}],
              'receivers':[{'position_m':p} for p in receivers]}
    gains, counts, geometry = [], [], []
    start = time.monotonic()
    with tempfile.TemporaryDirectory() as tmp:
        scene, triangles = radio.create_scene(city, config, Path(tmp), mats, buildings)
        solver = radio.rt.PathSolver(deterministic=True)
        for i, position in enumerate(sites):
            scene.transmitters['tx0'].position = position
            paths = solver(scene, max_depth=2, samples_per_src=args.samples, max_num_paths_per_src=32768,
                           los=True, specular_reflection=True, diffuse_reflection=False, refraction=False,
                           diffraction=False, seed=args.seed, synthetic_array=True)
            re, im = (np.asarray(x, dtype=np.float64).reshape(len(receivers), -1) for x in paths.a)
            valid = np.asarray(paths.valid).reshape(re.shape)
            power = re**2 + im**2
            valid = valid & np.isfinite(power) & (power > 0)
            gains.append(np.where(valid, power, 0).sum(axis=1).tolist())
            counts.append(valid.sum(axis=1).tolist())
            geometry.append(receiver_paths(paths,valid,power))
            if existing:
                if counts[-1] != existing['paths'][i] or not np.allclose(gains[-1], existing['gains'][i], atol=0, rtol=1e-6):
                    raise ValueError(f'Traced paths differ from the published gains at site {i+1}')
            if (i+1)%8==0:
                print(f'{i+1}/{len(sites)} sites traced, {time.monotonic()-start:.1f} s', flush=True)
    result = dict(city=city['id'], city_sha256=hashlib.sha256(args.city.read_bytes()).hexdigest(),
                  bounds=city['bounds'], sites=sites, receivers=receivers, gains=gains, paths=counts,
                  solver='Sionna RT '+radio.rt.__version__, frequency_hz=frequency, max_depth=2,
                  samples_per_site=args.samples, path_capacity=32768, seed=args.seed, triangles=triangles,
                  runtime_s=round(time.monotonic()-start, 3))
    from plan_network import write_atomic
    name = link_file
    if not existing:
        write_atomic(name,json.dumps(result,separators=(',', ':'),allow_nan=False).encode())
    rays = dict(schema=1,links_sha256=hashlib.sha256(name.read_bytes()).hexdigest(),paths=geometry)
    write_atomic(out/'receiver-rays.json', json.dumps(rays,separators=(',', ':'),allow_nan=False).encode())
    print(f'{name}: {len(sites)} sites, {len(receivers)} street receivers, {np.sum(counts)} valid paths')


if __name__ == '__main__':
    main()
