"""Present the measurements saved in a single worker publication."""
import csv
import functools
import hashlib
import io
import json
import math
from pathlib import Path
import posixpath
import re
from urllib.parse import quote

ROOT = Path(__file__).parent
BUILD = 'worker-workbenches-20261208.3'
WORKERS = {'opencode-02', 'opencode-06'}
ENTRY = {'index.html', 'evidence-studio/index.html'}
LEDGER = re.compile(r'raw/ledger(?:_v(\d+))?\.csv')
POOLED = re.compile(r'raw/decision(\d+)_pooled\.json')
RESULT = re.compile(r'raw/(run-\d+-t(\d+))/results\.json')
CACHE_FILES = ('raw/observations.json', 'raw/run_results.json', 'raw/experiment_run.json',
               'evidence-studio/data/records.json')


def mark(worker, entry, rows):
    preview = entry.get('preview') or {}
    if worker not in WORKERS or preview.get('kind') != 'html' or preview.get('path') not in ENTRY:
        return
    paths = (r[1] for r in rows if r[4] == preview['task'])
    if worker == 'opencode-02':
        eligible = any(LEDGER.fullmatch(p) or POOLED.fullmatch(p) for p in paths)
    else:
        eligible = any(p in CACHE_FILES or RESULT.fullmatch(p) for p in paths)
    if eligible:
        entry['result_reader'] = True
        # The snapshot service also refreshes when presentation changes without new worker data.
        preview['revision'] = hashlib.sha256((preview['revision'] + BUILD).encode()).hexdigest()


def finite(value):
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError('Invalid numeric observation')
    return value


def stock_model(paths, read):
    versions = []
    sources = []
    for version, path in sorted(((int(m[1] or 1), p) for p in paths if (m := LEDGER.fullmatch(p))), reverse=True)[:6]:
        metric_path = path.replace('ledger', 'metrics').replace('.csv', '.json')
        if metric_path not in paths:
            continue
        metrics = json.loads(read(metric_path))
        events = []
        for r in csv.DictReader(io.StringIO(read(path))):
            if r['event'] not in ('demand', 'order', 'arrival', 'reorder', 'reservation_cancel'):
                continue
            events.append([int(r['day']), r['sku'], r['event'],
                           *[int(r[k]) if r.get(k) else None for k in ('qty','demand','fulfilled','stock_after','arrival')]])
        if not events or not any(r[2] == 'demand' for r in events):
            continue
        versions.append(dict(version=version, events=events, expiry=metrics.get('_expiry_days')))
        sources.extend((path, metric_path))
    if not versions:
        raise ValueError('No reservation ledger')
    return 'stock', {'versions': versions}, sources


def policy_model(paths, read):
    for study, path in sorted(((int(m[1]), p) for p in paths if (m := POOLED.fullmatch(p))), reverse=True):
        d = json.loads(read(path))
        if 'per_scale' not in d or 'decision' not in d:
            continue
        levels = []
        for k, row in sorted(d['per_scale'].items(), key=lambda t: float(t[0])):
            levels.append(dict(scale=float(k), cost=finite(row['mean_est_minus_certified_cu']),
                               lo=finite(row['ci95_lo']), hi=finite(row['ci95_hi']),
                               fired=finite(row['n_fired_total']), runs=finite(row['n_runs_total'])))
        if levels:
            return 'policy', dict(study=study, levels=levels, gates=d['decision'], rule=d['pre_registered_rule'],
                                  scenarios=d['n_scenarios_total'], units=d['units']), [path]
    raise ValueError('No pooled decision')


TITLES = {'baseline_first':'Cold start', 'baseline_second':'Warm cache', 'after_corruption':'Recovery',
          'old_first':'Baseline · first run', 'old_corrupt':'Baseline · changed cache',
          'new_first':'Candidate · first run', 'new_truncate':'Candidate · truncated entry',
          'old':'Baseline', 'new':'Candidate', 'baseline':'Baseline', 'recover':'Recovery', 'after_corrupt':'Changed cache'}


def cache_model(paths, read):
    for path in CACHE_FILES:
        if path not in paths:
            continue
        records = json.loads(read(path))
        if not isinstance(records, dict):
            continue
        runs = []
        for key, r in records.items():
            if not isinstance(r, dict) or type(r.get('hit')) is not bool:
                continue
            if 'elapsed_s' in r:
                ms = finite(r['elapsed_s']) * 1000
            elif 'elapsed_ms' in r:
                ms = finite(r['elapsed_ms'])
            else:
                continue
            result = next((str(r[k]) for k in ('result','result_sum','result_sha256') if r.get(k) is not None), None)
            runs.append(dict(key=key, label=TITLES.get(key,key.replace('_',' ')), hit=r['hit'], ms=ms, result=result,
                             recompute=r.get('recompute'), error=r.get('error'), recovery=r.get('recovery_cost_ms')))
        if runs:
            return 'cache', {'runs': runs}, [path]
    raise ValueError('No measured cache run')


def traversal_model(paths, read, text):
    title = re.search(r'<title[^>]*>(.*?)</title>',text,re.I|re.S)
    turn = re.search(r'\bt(\d+)\b',title[1],re.I) if title else None
    for number, path in sorted(((int(m[2]), p) for p in paths if (m := RESULT.fullmatch(p))),reverse=True):
        if turn and number != int(turn[1]):
            continue
        d = json.loads(read(path))
        if 'part_B_reversed_cell' not in d:
            continue
        b = d['part_B_reversed_cell']
        parent = 'raw/'+d['parent_run']+'/results.json'
        if parent not in paths:
            continue
        evidence = json.loads(read(parent))['evidence']
        if not str(evidence.get('labels','')).lower().startswith('1-based') or not any('d23c8' in s for s in evidence.get('membership_identical_across',[])):
            continue
        forward = [int(x)-1 for x in evidence['membership']]
        n = int(evidence['n_stems'])
        if n<=0 or n>2000 or len(forward)!=b['reference_cell_d23c8_forward']['early_n']:
            raise ValueError('Unmatched traversal receipts')
        data = dict(turn=number, count=n, forward=forward, reverse=b['early_traversal_positions'],
                    censoredForward=d['part_A_order_derivation']['censoring_saved_cells']['cap8_delay23.json'],
                    censoredReverse=b['censored_positions'], early=b['minority_median'], usual=b['majority_median'],
                    elapsed=b['cell_wall_s_reversed'], overlap=b['n_match_stem_ranks'], restored=b['cache_integrity_restored'])
        return 'traversal', data, [path,parent]
    raise ValueError('No paired traversal receipt')


@functools.lru_cache(maxsize=8)
def render(catalog, bundle, worker, name):
    with catalog.lock:
        task, manifest = catalog.db.execute('select task,manifest from render_bundles where id=? and worker=?',(bundle,worker)).fetchone()
    paths = json.loads(manifest)
    def read(path):
        with catalog.lock:
            file,_,size,_=catalog.asset(paths[path])
        if size>2_500_000:
            raise ValueError('Unsupported receipt size')
        return file.read_text(errors='replace')
    if worker=='opencode-02':
        out=policy_model(paths,read) if any(POOLED.fullmatch(p) for p in paths) else stock_model(paths,read)
    elif any(p in paths for p in CACHE_FILES):
        try:
            out=cache_model(paths,read)
        except ValueError:
            out=traversal_model(paths,read,read(name))
    else:
        out=traversal_model(paths,read,read(name))
    mode, data, sources=out
    family='inventory' if worker=='opencode-02' else 'pipeline'
    data.update(mode=mode,task=task,sources=[dict(path=p,href=quote(posixpath.relpath(p,posixpath.dirname(name) or '.'),safe='/')) for p in sources])
    html=(ROOT/(family+'-workbench.html')).read_text()
    js=(ROOT/(family+'-workbench.js')).read_text()
    chart=(ROOT/'basic-table-vendor/chart-4.5.1.js').read_text().split('//# sourceMappingURL=')[0] if family=='inventory' else ''
    if '/' in name and 'index.html' in paths:
        html=html.replace('href="?worker-view=1"', 'href="../index.html?worker-view=1"')
    return html.replace('/* CHART */',chart).replace('/* APP */',js).replace('/* RECEIPT */',json.dumps(data,ensure_ascii=True,allow_nan=False,separators=(',',':')).replace('<','\\u003c'))


def present(catalog,bundle,worker,name):
    if worker not in WORKERS or name not in ENTRY:
        return None
    try:
        return render(catalog,bundle,worker,name)
    except (ValueError,TypeError,KeyError,IndexError,OSError):
        return None
