"""Run inside the worker sandbox only. Score executable proposals, never execute worker code on the host."""
import random, hashlib, sys, time, json, subprocess, os, sqlite3, tempfile, traceback, statistics, importlib.util, html
from pathlib import Path
ROOT=Path(__file__).resolve().parent
SPECS={
 'opencode-01':('Rail Dispatch','dispatch.py','Passenger delay','passenger-min'),
 'opencode-02':('Warehouse Robotics','planner.cpp','Last delivery','seconds'),
 'opencode-04':('Engineering Change Review','retrieve.py','Grounded answers','%'),
 'hermes-07':('Production Debugging','orders.py','SQL reads','queries')}
def write(name,obj):
    path=Path(name)
    p=path.with_suffix(path.suffix+'.part')
    p.write_text(obj if isinstance(obj,str) else json.dumps(obj,allow_nan=False,ensure_ascii=False))
    p.replace(path)
def digest(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def departure_case(r):
    # 15:25..18:25, San Francisco, Caltrain weekday Jan 27 2025. Relative to 15:00.
    slots=[25,48,55,80,85,108,115,140,145,168,175,200,205]
    return [dict(id=i,due=s,ready=s-r.randint(15,21)+r.choice([0,0,0,14,19,25]),dwell=r.randint(7,14),
                 riders=r.randrange(90,560),connection=s+r.randint(4,17)) for i,s in enumerate(slots)]
def rail(r,agent):
    trains=departure_case(r)
    closure=(r.randrange(2),r.randint(53,89),r.randint(117,135))
    order=agent.dispatch([dict(t) for t in trains],closure) if agent else list(range(len(trains)))
    if type(order)!=list or not all(type(i)==int for i in order) or sorted(order)!=list(range(len(trains))):
        raise ValueError('dispatch must return each integer train ID exactly once')
    free=[0,0];throat=0;rows=[];delay=miss=0
    for i in order:
        t=trains[i]; choices=[]
        for p in range(2):
            enter=max(free[p],t['ready'])
            leave=max(t['due'],enter+t['dwell'],throat)
            if closure[0]==p and enter<closure[2] and leave+2>closure[1]:
                enter=max(enter,closure[2]);leave=max(t['due'],enter+t['dwell'],throat)
            choices.append((leave,enter,p))
        leave,enter,p=min(choices)
        free[p]=leave+2;throat=leave+4
        delay+=(leave-t['due'])*t['riders'];miss+=int(leave>t['connection'])
        rows.append(dict(t,enter=enter,leave=leave,platform=p))
    # Independent feasibility audit.
    for j,t in enumerate(rows):
        assert t['enter']>=t['ready'] and t['leave']>=max(t['due'],t['enter']+t['dwell'])
        assert not(t['platform']==closure[0] and t['enter']<closure[2] and t['leave']+2>closure[1])
        for prev in rows[:j]:
            assert prev['leave']+4<=t['leave']
            if prev['platform']==t['platform']:assert prev['leave']+2<=t['enter']
    return dict(score=delay,extra=f'{miss} missed connections',trains=rows,closure=closure)
def warehouse(r,agent):
    orders=[dict(id=i,aisle=r.randrange(1,11),qty=r.randint(1,5),due=r.randint(45,240)) for i in range(24)]
    if agent:
        lines=[str(len(orders))]+['{id} {aisle} {qty} {due}'.format(**o) for o in orders]
        raw=subprocess.run(['./planner'],input='\n'.join(lines)+'\n',text=True,capture_output=True,check=True,timeout=4)
        plan=[tuple(map(int,l.split())) for l in raw.stdout.splitlines() if l.strip()]
    else: plan=[(i,i%4) for i in range(len(orders))]
    if sorted(i for i,b in plan)!=list(range(24)) or any(b not in range(4) for _,b in plan):
        raise ValueError('Expected all orders once, zero based IDs and robots 0..3')
    robots=[0]*4;charge=[64]*4;pack=0;gates=set();rows=[];walk=0
    # Private one-way pick lanes, one shared intersection and one pack station.
    for i,b in plan:
        o=orders[i];x=o['aisle'];distance=2*x+4;at=robots[b];charging=charge[b]<distance
        if charging:charge[b]=64;at+=26
        charge[b]-=distance
        cross=at+distance+o['qty']*2
        while cross in gates or cross+1 in gates or cross-1 in gates:cross+=1
        gates.add(cross);robots[b]=cross+2;walk+=distance
        rows.append(dict(o,bot=b,start=at,cross=cross,charge=charge[b],charging=charging))
    rows.sort(key=lambda o:o['cross'])
    for o in rows:
        o['pack']=max(pack,o['cross']+2);pack=o['finish']=o['pack']+2+o['qty']
    assert all(o['charge']>=0 for o in rows) and len(gates)==24
    assert all(a['finish']<=b['pack'] and a['cross']+2<=b['cross'] for a,b in zip(rows,rows[1:]))
    assert sum(x['qty'] for x in rows)==sum(x['qty'] for x in orders)
    late=sum(o['finish']>o['due'] for o in rows)
    return dict(score=pack,extra=f'{86400/pack:.0f} orders/h · {late} late · {walk} m',orders=rows)
def corpus():
    docs=[]
    for i,part in enumerate(['encoder','fan','relay','inverter','display','charger','bearing','seal']):
        for j,model in enumerate(['K2','K3','M5']):
            for rev in (1,2):
                n=100*i+10*j+rev
                docs.append(dict(page=len(docs)+1,model=model,part=part,rev=rev,low=1000+200*j,high=1199+200*j,
                    action=['inspect','replace','retain','upgrade'][n%4]+' '+part+' kit '+str(300+n),
                    notice='EC-'+str(2100+10*i+j),state='released' if rev==2 else 'superseded'))
    return docs
def review(r,agent):
    docs=corpus(); qs=[];answers=[]
    for i,d in enumerate(r.sample(docs[1::2],12)):
        serial=r.randint(d['low'],d['high'])+(400 if i%4==3 else 0)
        q=f"What is the current {d['part']} action for {d['model']} serial {serial}?"
        truth=d if serial<=d['high'] else None
        got=agent.retrieve(q,[dict(x) for x in docs]) if agent else next(x['page'] for x in docs if x['part']==d['part'] and x['model']==d['model'])
        if got is not None and (type(got)!=int or not 1<=got<=len(docs)):raise ValueError('Return integer page number or None')
        src=docs[got-1] if got else None
        ok=src==truth
        answers.append(dict(question=q,page=got,notice=src['notice'] if src else '',answer=src['action'] if src else 'Insufficient evidence',ok=ok))
    count=sum(a['ok'] for a in answers)
    return dict(score=round(100*count/len(answers),1),extra=f'{count} of 12 supported · {sum(a["page"]==None for a in answers)} abstentions',answers=answers,docs=docs)
def process(db, events):
    # Contract: return {sku: total_quantity} over all unique persisted orders.
    for order_id, sku, qty in events:
        db.execute('INSERT OR REPLACE INTO orders VALUES (?,?,?)',(order_id,sku,qty))
    db.commit()
    result={}
    for row in db.execute('SELECT sku FROM orders'):
        sku=row[0]
        result[sku]=db.execute('SELECT SUM(qty) FROM orders WHERE sku=?',(sku,)).fetchone()[0]
    return result
import inspect
BROKEN=inspect.getsource(process)
def debug(r,agent):
    events=[(i,'SKU-'+str(r.randrange(19)),r.randint(1,8)) for i in range(450)]
    workload=[events[:240],events[:20]+events[240:]+[(1,'SKU-X',55)],events[:96]]
    with tempfile.TemporaryDirectory() as td:
        file=Path(td)/'orders.db';spans=[];known={};passed=0
        for name,batch in zip(('Ingest','Retry + conflicting ID','Reopen + replay'),workload):
            db=sqlite3.connect(file)
            db.execute('CREATE TABLE IF NOT EXISTS orders(id INTEGER PRIMARY KEY,sku TEXT,qty INTEGER)')
            for i,s,q in batch: known.setdefault(i,(s,q))
            trace=[];db.set_trace_callback(lambda sql:trace.append(sql.split()[0].upper()))
            begin=time.perf_counter_ns();out=agent.process(db,list(batch));ms=(time.perf_counter_ns()-begin)/1e6
            db.close()
            with sqlite3.connect(file) as audit:
                actual={i:(s,q) for i,s,q in audit.execute('SELECT id,sku,qty FROM orders')}
            audit.close()
            wanted={}
            for s,q in known.values():wanted[s]=wanted.get(s,0)+q
            ok=actual==known and out==wanted
            reads=sum(k in ('SELECT','WITH') for k in trace)
            passed+=int(ok);spans.append(dict(name=name,ms=round(ms,3),reads=reads,ok=ok,rows=len(actual)))
    return dict(score=sum(x['reads'] for x in spans),extra=f'{passed}/3 checks passed · {sum(s["ms"] for s in spans):.1f} ms',spans=spans)
# Read-only benchmark preview. This path never loads a worker file or evaluates a proposal.
from functools import lru_cache
@lru_cache(maxsize=64)
def starter(ident,run):
    if ident not in SPECS or not run:return None
    import sys
    r=random.Random(int(hashlib.sha256(run.encode()).hexdigest()[:7],16))
    if ident=='opencode-01':
        b=rail(r,None)
        rows=[(f"Train {t['id']+1} · P{t['platform']+1}",t['leave']-t['due']) for t in b['trains']]
        detail='Minutes late by departure'
    elif ident=='opencode-02':
        b=warehouse(r,None)
        rows=[(f"Robot {i+1}",sum(o['bot']==i for o in b['orders'])) for i in range(4)]
        detail='Orders per robot'
    elif ident=='opencode-04':
        b=review(r,None)
        rows=[(q['notice']+' · page '+str(q['page']),q['question']) for q in b['answers'][:4]]
        detail='First keyword matches · unverified'
    else:
        b=debug(r,sys.modules[__name__])
        rows=[(s['name'],s['reads']) for s in b['spans']]
        detail='SQL reads by batch'
    return dict(score=b['score'],unit=SPECS[ident][3],extra=b['extra'],rows=rows,detail=detail)

def loadmodule(path):
    spec=importlib.util.spec_from_file_location('candidate',path)
    mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod);return mod
def main():
    ident,task,run,action=sys.argv[1:]
    name,src,metric,unit=SPECS[ident]
    lab=['rail','warehouse','review','debug'][list(SPECS).index(ident)]
    target=Path('/workspace/deliverables')/task
    target.mkdir(parents=True,exist_ok=True);os.chdir(target)
    seed=int(hashlib.sha256(run.encode()).hexdigest()[:7],16)
    # A continuation can repeat init. Keep the current run's last measured
    # replay until a new test replaces it, including when edits are underway.
    if action=='init' and Path('index.html').is_file():
        try:
            old=json.loads(Path('experiment.json').read_bytes())
            if (old['worker'],old['task'],old['run'])==(ident,task,run):
                print('Resuming',run,old['stage'],'· test any new edits before publication')
                return
        except (OSError,KeyError,TypeError,ValueError):pass
    if lab=='review':write('service-manual.json',corpus())
    if lab=='debug':
        write('original.py',BROKEN)
        if not Path(src).exists():write(src,BROKEN)
    def score(i,agent):
        if lab=='debug' and not agent:agent=loadmodule('original.py')
        return globals()[lab](random.Random(seed+i),agent)
    base=score(0,None)
    report=dict(version=1,worker=ident,task=task,run=run,title=name,lab=lab,metric=metric,unit=unit,
                baseline=base,seed=seed,source=src,stage='Baseline measured',created=time.time())
    def publish():
        report['updated']=time.time()
        write('experiment.json',report)
        view=(ROOT/'field.html').read_text().replace('/*RECEIPT*/null',json.dumps(report).replace('<','\\u003c'))
        write('index.html',view)
        print(json.dumps({k:v for k,v in report.items() if k not in ('baseline','candidate')},indent=1)[:1000])
        print('Baseline',base['score'],base['extra'])
    if action=='init':
        publish();return
    if action not in ('test','publish'):raise ValueError('Use init, test or publish')
    try:
        report['source_hash']=digest(src)
        if lab=='warehouse':
            p=subprocess.run(['g++','-std=c++17','-O2',src,'-o','planner'],text=True,capture_output=True,timeout=40)
            if p.returncode:raise ValueError(p.stderr[:600])
            agent=True
        else:agent=loadmodule(src)
        observations=[]
        for i in range(6):
            ref=score(i,None);obs=score(i,agent)
            if i==0:report['candidate']=obs
            observations.append([ref['score'],obs['score']])
            if lab=='debug' and (any(not s['ok'] for s in obs['spans']) or obs['score']>10):
                raise ValueError('Persist original events across retries and restarts. Use at most 10 SQL reads per case.')
        report.update(stage='Replay complete',runs=observations)
        if lab=='debug':
            import difflib
            report['diff']=list(difflib.unified_diff(BROKEN.splitlines(),Path(src).read_text().splitlines(),lineterm=''))[:60]
        if lab=='review' and statistics.mean(x[1] for x in observations)<80:raise ValueError('Below 80% grounded answers. Check serial ranges and revision state.')
        if lab in ('warehouse','rail') and all(a==b for a,b in observations):raise ValueError('No scheduling change measured in any case')
    except Exception as exc:
        report.update(stage='Repair needed',error=type(exc).__name__+': '+str(exc)[:240]);publish();raise
    print('Candidate',report['candidate']['score'],report['candidate']['extra'])
    if action=='publish':
        report['stage']='Verified'
        write('result.json',dict(run=run,worker=ident,source_sha256=report['source_hash'],cases=observations))
    publish()
    if action=='publish':
        files=[src,'index.html','experiment.json','result.json']
        write('artifact-manifest.json',dict(worker=ident,task=task,entrypoint='index.html',title=name,artifacts=[dict(path=f,sha256=digest(f)) for f in files]))
        write('run-complete.json',dict(run=run,result='result.json',observation=f'{metric}: {observations[0]} across matched baseline and candidate.'))
if __name__=='__main__':main()
