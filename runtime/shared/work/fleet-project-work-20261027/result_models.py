"""Translate supported worker receipts into chart series and table rows."""
import json
import math
import posixpath
import re


def embedded(text, variable):
    start = re.search(r'\bconst\s+' + variable + r'\s*=\s*', text)
    if not start:
        raise ValueError('Missing embedded records')
    return json.JSONDecoder().raw_decode(text[start.end():])[0]


def view(label, columns, rows, *, note='', chart=None, sources=()):
    return dict(label=label, columns=columns, rows=rows, note=note, chart=chart, sources=list(sources))


def chart(kind, x, y, datasets, labels=None):
    return dict(kind=kind, x=x, y=y, series=datasets, labels=labels)


def series(label, data):
    return dict(label=label, data=data)


def number(value):
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError('Expected a finite measurement')
    return value


def latency(read, paths, name, text):
    sources = ['raw/parent.json', 'raw/challenger.json']
    datasets, rows = [], []
    for label, path in zip(['Parent','Challenger'], sources):
        d = read(path)
        points = []
        for e in d['events']:
            rows.append([label, d['strategy'], e.get('worker'), e.get('event'), e.get('wo_id'), e.get('equip'), e.get('wo_reason'), e.get('res_reason'), e.get('latency_ms')])
            if e.get('latency_ms') is not None:
                points.append(dict(x=number(e['worker']), y=number(e['latency_ms'])))
        datasets.append(series(label, points))
    return [view('Transaction latency', ['Run','Strategy','Worker','Event','Order','Part','Order outcome','Reservation outcome','Latency (ms)'], rows,
                 chart=chart('scatter','Worker ID','Latency (ms)',datasets),sources=sources)]


def intervals(read, paths, name, text):
    a, b = 'raw/decisions.json', 'raw/query_decisions.json'
    rows = [[r['tenant'],r['asset_id'],r['doc_id'],r['version'],r['valid_from'],r.get('valid_to'),r['interval_hours'],r['span_start'],r['span_end']] for r in read(a)]
    v = view('Service intervals',['Tenant','Asset','Document','Version','Valid from','Valid to','Interval (h)','Span start','Span end'], rows, sources=[a])
    v['asOf'] = [4,5]
    lookups = [[r['query']['tenant'],r['query']['asset_id'],r['query']['as_of'],r['chosen_doc_id'],r['interval_hours'],str(r['span'])] for r in read(b)]
    return [v, view('Recorded lookups',['Tenant','Asset','As of','Selected document','Interval (h)','Source span'],lookups,sources=[b])]


def capacity(read, paths, name, text):
    policies = list(embedded(text,'agg'))
    files = sorted(p for p in paths if re.fullmatch(r'raw/seed\d+_[a-zA-Z0-9_]+\.json',p) and p.split('_',1)[1][:-5] in policies)
    if not 1 <= len(files) <= 64:
        raise ValueError('Unsupported replication set')
    runs = [read(p)['metrics'] for p in files]
    if any(m['policy'] not in policies or p != f"raw/seed{m['seed']}_{m['policy']}.json" for p,m in zip(files,runs)):
        raise ValueError('Seed identity mismatch')
    rows = [[m.get(k) for k in ['policy','seed','completed','rejections','dropped','mean_wait','p95_turnaround']] for m in runs]
    views = []
    for label, key, unit in [('P95 turnaround','p95_turnaround','Simulated time units'),('Mean wait','mean_wait','Simulated time units'),('Rejected jobs','rejections','Jobs')]:
        datasets = [series(p,[dict(x=m['seed'],y=number(m[key])) for m in sorted(runs,key=lambda r:r['seed']) if m['policy']==p]) for p in policies]
        views.append(view(label,['Policy','Seed','Completed','Rejected','Dropped','Mean wait','P95 turnaround'],rows,chart=chart('line','Replication seed',unit,datasets),sources=files))
    return views


def journal(read, paths, name, text):
    views = []
    for attempt, run in embedded(text,'data'):
        rows = []
        for stage, record in run['stages'].items():
            if record.get('error'):
                rows.append([stage,None,record['error']])
            for e in record.get('events',[]):
                elapsed = (number(e['t'])-number(run['start_ts']))*1000 if e.get('t') is not None else None
                rows.append([stage,elapsed,e['msg']])
        if rows:
            views.append(view(attempt.replace('_',' '),['Stage','Time from attempt start (ms)','Journal entry'],rows,note=run['run_id']))
    return views


def pipeline(read, paths, name, text):
    path='raw/experiment_run.json'
    d=read(path)
    rows=[]
    for k in ['old','new']:
        r=d[k]
        rows.append([k,r['hit'],r['elapsed_ms'],r.get('recovery_cost_ms'),r.get('error'),r.get('result_sha256')])
    return [view('Cache recovery',['Implementation','Cache hit','Elapsed (ms)','Recovery cost (ms)','Recorded error','Result SHA-256'],rows,
                 chart=chart('bar','Implementation','Elapsed time (ms)',[series('Measured elapsed time',[r[2] for r in rows])],[r[0] for r in rows]),sources=[path])]


def membership(read, paths, name, text):
    turn=re.search(r'<title>[^<]{0,60}?\b(t\d+)\s*:',text,re.I)[1]
    path, = [p for p in paths if re.fullmatch(r'raw/run-\d+-'+turn+r'/results\.json',p)]
    d=read(path)
    if path.split('/')[1]!=d['run']:
        raise ValueError('Run identity mismatch')
    periods=sorted([[int(k),number(v['agreement'])*100] for k,v in d['HA_rank_modk']['all'].items()])
    sizes=sorted([[int(k),v['member'],v['total'],100*number(v['membership_rate'])] for k,v in d['HB_size']['profile'].items()])
    h=d['HC_nulls']
    controls=[[key.replace('_',' '),h['observed'],v['min'],v['median'],v['max'],v['p_one_sided']] for key,v in h.items() if isinstance(v,dict) and 'median' in v]
    return [view('Rank periodicity',['Period (ranks)','Agreement (%)'],periods,chart=chart('line','Period (ranks)','Agreement (%)',[series('Observed agreement',[dict(x=k,y=v) for k,v in periods])]),sources=[path]),
            view('Size classes',['Size','Members','Total','Membership (%)'],sizes,chart=chart('bar','Recorded size','Members (%)',[series('Membership',[r[-1] for r in sizes])],[str(r[0]) for r in sizes]),sources=[path]),
            view('Resampling controls',['Control','Observed pairs','Minimum','Median','Maximum','One-sided p'],controls,note=h['stat'],sources=[path]),
            view('Member ranks',['Registry rank'],[[v] for v in d['evidence']['membership']],note=d['evidence']['labels'],sources=[path])]


def display(value):
    if isinstance(value,(dict,list)):
        return json.dumps(value,ensure_ascii=False,indent=1)
    return value


def corpus(read, paths, name, text):
    files=sorted((p for p in paths if re.fullmatch(r'experiments_v\d+\.json',p)),key=lambda p:int(p[13:-5]),reverse=True)[:24]
    views=[]
    for p in files:
        d=read(p)
        if 'turn' not in d:
            continue
        rows=[]
        for k in ('hypothesis','question','baseline','candidate','objective','constraints','result_verdict','evidence'):
            if k in d:
                rows.append([k.replace('_',' ').capitalize(),display(d[k])])
        for k,v in (d.get('executed_observations') or {}).items():
            rows.append([k.replace('_',' ').capitalize(),display(v)])
        for k in ('checks','limitations','next_decision'):
            if k in d:
                rows.append([k.replace('_',' ').capitalize(),display(d[k])])
        if rows:
            views.append(view(p[12:-5],['Recorded field','Worker result'],rows,note='Worker turn '+str(d['turn']),sources=[p]))
    return views


def diffusion(read, paths, name, text):
    refs=re.findall(r"fetch\(['\"]([^'\"]+\.json)['\"]\)",text)
    if len(refs)!=2:
        raise ValueError('Expected a paired experiment')
    files=[posixpath.normpath(posixpath.join(posixpath.dirname(name),r)) for r in refs]
    series_list, rows = [], []
    for p in files:
        run=read(p)
        history=run['energies']
        if not 2<=len(history)<=32000:
            raise ValueError('Unsupported energy history')
        label=posixpath.basename(p).split('_',1)[0].capitalize()
        initial=number(run['initial_energy'])
        points=[dict(x=i,y=100*number(v)/initial) for i,v in enumerate(history)]
        series_list.append(series(label,points))
        rows.append([label,run['Dx'],run['Dy'],run['theta_deg'],run['dt'],len(history),initial,run['final_energy']])
    return [view('Energy history',['Run','Dx','Dy','Angle (°)','Time step','Samples','Initial energy','Final energy'],rows,
                 chart=chart('line','Recorded step','Initial energy remaining (%)',series_list),sources=files)]
