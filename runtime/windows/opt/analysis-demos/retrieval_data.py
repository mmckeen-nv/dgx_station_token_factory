"""Read immutable Retrieval Evaluation measurements from the local swarm catalog."""
from collections import Counter
from functools import lru_cache
import csv
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import sqlite3

STORE = Path(os.environ['ANALYSIS_CATALOG'])
ID = re.compile(r'[a-f0-9]{64}')
ARMS = ('baseline', 'challenger')


def database():
    return sqlite3.connect(STORE.joinpath('catalog.sqlite').resolve().as_uri() + '?mode=ro', uri=True, timeout=10)


def resolve(entry):
    with database() as db:
        if not entry:
            found = db.execute("""select c.id from current_artifacts c where c.worker='hermes-10'
                and c.path='index.html' and (exists (select 1 from current_artifacts d where
                d.worker=c.worker and d.task=c.task and d.path='raw/evaluation_results.js')
                or (select count(*) from current_artifacts d where d.worker=c.worker and d.task=c.task
                and d.path in ('raw/baseline_dev.json','raw/challenger_dev.json','raw/baseline_eval.json','raw/challenger_eval.json'))=4)
                order by c.task desc limit 1""").fetchone()
            entry = found[0] if found else ''
        if not ID.fullmatch(entry) or not db.execute("select 1 from artifacts where id=? and worker='hermes-10' and path='index.html'", (entry,)).fetchone():
            raise ValueError('Retrieval publication unavailable')
    connection = http.client.HTTPConnection('__DGX_LOOPBACK__', int(os.environ['ANALYSIS_CATALOG_PORT']), timeout=15)
    try:
        connection.request('HEAD', '/api/preview/' + entry)
        response = connection.getresponse()
        target = response.getheader('Location', '')
    finally:
        connection.close()
    match = re.fullmatch(r'/api/lab-view/([0-9a-f]{64})/index.html', target)
    if not match:
        raise ValueError('The catalog has not assembled this publication')
    return match[1]


def read_object(db, manifest, name):
    record = db.execute("select sha256,size from artifacts where id=? and worker='hermes-10' and path=?", (manifest[name], name)).fetchone()
    if not record or not ID.fullmatch(record[0]) or record[1] > 64*1024**2:
        raise ValueError('Unrecognized retrieval evidence')
    raw = (STORE/'objects'/record[0]).read_bytes()
    if len(raw) != record[1] or hashlib.sha256(raw).hexdigest() != record[0]:
        raise ValueError('Retrieval evidence failed its integrity check')
    return raw


def store_row(a, split, scores, documents):
    return [split, str(a.get('tenant') or ''), str(a['question']), a.get('as_of'), *scores, *documents]


def linux_data(db, manifest):
    rows = []
    for suffix, split in [('eval','Held out'), ('dev','Development')]:
        pairs = [json.loads(read_object(db, manifest, f'raw/{arm}_{suffix}.json')) for arm in ARMS]
        for a,b in zip(*pairs, strict=True):
            if any(a.get(k) != b.get(k) for k in ('question','tenant','as_of')):
                raise ValueError('Baseline and challenger query identities differ')
            rows.append(store_row(a,split,[x['citation_correct'] for x in (a,b)], [x.get('top_doc_id') for x in (a,b)]))
    return rows, {}


def station_data(db, manifest):
    raw = read_object(db, manifest, 'raw/evaluation_results.js').decode()
    prefix = re.match(r'\s*window\.EVAL_DATA\s*=\s*', raw)
    if not prefix:
        raise ValueError('Unknown evidence format')
    decoder = json.JSONDecoder()
    data, end = decoder.raw_decode(raw, prefix.end())
    # Later worker releases append versioned JSON assignments to the initial fixture.
    # Read only their values. No worker-authored JavaScript is executed by the service.
    assignment = re.compile(r'\s*;?(?:\s|//[^\n]*(?:\n|$))*window\.EVAL_DATA\.(v[\w]+)\s*=\s*')
    while (next_value := assignment.match(raw, end)):
        value, end = decoder.raw_decode(raw, next_value.end())
        data[next_value[1]] = value
    rows = []
    for entry, split in zip(data['rows'], data['row_split'], strict=True):
        if split not in ('dev','test'):
            raise ValueError('Unknown experiment split')
        arms = [entry[k] for k in ARMS]
        rows.append(store_row(entry,'Held out' if split=='test' else 'Development',
                              [x.get('citation_ok') for x in arms], [x.get('doc_id') for x in arms]))
    checks = {}
    for key, value in data.items():
        match = re.fullmatch(r'v(\d+)_checks', key)
        if match and isinstance(value,list) and value and all(isinstance(x,dict) and 'gate' in x and 'status' in x for x in value):
            checks[int(match[1])] = [[str(r.get(k,'')) for k in ('gate','status','check','detail')] for r in value]
        revision = re.fullmatch(r'v(\d+)', key)
        path = f'checks_{key}.csv'
        if revision and path in manifest and isinstance(value,dict) and path in str(value.get('checks','')):
            records = list(csv.DictReader(read_object(db,manifest,path).decode('utf-8-sig').splitlines()))
            if records and {'name','status','detail'}.issubset(records[0]):
                checks[int(revision[1])] = [[r['name'].split('_',1)[0],r['status'],r['name'],r['detail']] for r in records]
    return rows, checks


@lru_cache(maxsize=4)
def study(bundle):
    if not ID.fullmatch(bundle):
        raise ValueError('Invalid publication')
    with database() as db:
        result = db.execute("select task,manifest from render_bundles where id=? and worker='hermes-10'", (bundle,)).fetchone()
        if not result:
            raise ValueError('Published retrieval evidence is unavailable')
        task, raw = result
        manifest = json.loads(raw)
        rows, checks = (station_data if 'raw/evaluation_results.js' in manifest else linux_data)(db, manifest)
    return task, rows, checks


def compare(rows, split, tenant, change, query):
    filtered = []
    for fold, owner, question, as_of, before, after, doc1, doc2 in rows:
        if fold != split or (tenant != 'All' and tenant != owner):
            continue
        if query.casefold() not in (' '.join(str(t or '') for t in [owner,question,as_of,doc1,doc2])).casefold():
            continue
        if change == 'Changed' and before == after or change == 'Lost citation' and (before,after) != (True,False):
            continue
        filtered.append((owner,question,as_of,before,after,doc1,doc2))
    counts = [Counter(x[i] for x in filtered) for i in (3,4)]
    def score(c):
        n=c[True]+c[False]
        return f'{c[True]} / {n}' if n else 'No scored citations'
    summary=f'**{len(filtered)} matching queries**　 Baseline valid citations **{score(counts[0])}**　 Challenger **{score(counts[1])}**'
    status={True:'Valid', False:'Invalid', None:'Unscored'}
    table=[[q,o,a or '—',status[b],status[c],d or '—',e or '—'] for o,q,a,b,c,d,e in filtered]
    return summary, table
