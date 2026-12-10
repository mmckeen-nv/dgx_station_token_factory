"""Deterministic, novel private-user requests and independently checkable cases."""
import hashlib,json,random
from pathlib import Path

TRANSITIONS={'new':['assigned','canceled'],'assigned':['in_progress','canceled'],'in_progress':['done','assigned'],'done':['assigned'],'canceled':[]}

def simulate(jobs,policy,quantum=3):
    pending=sorted(range(len(jobs)),key=lambda i:(jobs[i]['arrival'],i));ready=[];left={i:jobs[i]['duration'] for i in pending};out={};t=0
    while pending or ready:
        if not ready and pending:t=max(t,jobs[pending[0]]['arrival'])
        while pending and jobs[pending[0]]['arrival']<=t:ready.append(pending.pop(0))
        if policy=='sjf':ready.sort(key=lambda i:(left[i],jobs[i]['arrival'],i))
        i=ready.pop(0);out.setdefault(i,{'id':jobs[i]['id'],'start':t})
        spend=min(left[i],quantum) if policy=='round_robin' else left[i];t+=spend;left[i]-=spend
        while pending and jobs[pending[0]]['arrival']<=t:ready.append(pending.pop(0))
        if left[i]>0:ready.append(i)
        else:out[i]['finish']=t;out[i]['wait']=t-jobs[i]['arrival']-jobs[i]['duration']
    return [out[i] for i in range(len(jobs))]

def make_basic(worker,sequence,corpus=None):
    # Preserve an already assigned case across a controller/code restart.
    if worker.get('root'):
        assigned=Path(worker['root'])/'inputs'/f'job-{sequence:06d}.json'
        if assigned.exists():
            frozen=json.loads(assigned.read_text())
            if frozen.get('sequence')!=sequence or frozen.get('project')!=worker['project']:raise ValueError('Assigned case identity mismatch')
            return frozen
    seed=int(hashlib.sha256(f'{worker["id"]}:{sequence}'.encode()).hexdigest()[:12],16);rng=random.Random(seed)
    case={'seed':seed,'sequence':sequence,'project':worker['project'],'purpose':worker['brief']}
    if worker['project']=='atlas':
        cases=[]
        for i in range(8):
            asset=rng.randrange(40) if i<7 else 900;tenant=rng.choice(['north','south']);date=rng.choice([None,'2026-02-15','2026-03-15','2026-04-15'])
            cases.append({'id':f'q{i}','tenant':tenant,'asset_id':f'AX-{asset:03d}','as_of':date,'question':f'What is the service interval for AX-{asset:03d}?'})
        case['questions']=cases
        instruction='Answer every question from the supplied corpus. evidence.json must contain answers:[{id,answer_hours:integer-or-null,doc_id:string-or-null,quote:string-or-null,sha256:string-or-null}]. Use the latest eligible source for its tenant/date; abstain with null fields if absent. Quote a real source substring.'
    elif worker['project']=='scheduler':
        case['jobs']=[{'id':f'j{i}','project':f'P{i%4}','arrival':rng.randrange(0,30),'duration':rng.randrange(1,20)} for i in range(12)]
        case['quantum']=rng.randrange(1,7)
        instruction='Run the exact FIFO, SJF and round-robin rules in CONTRACT.md on this new trace. evidence.json must contain policies:{fifo:[{id,start,finish,wait}],sjf:[...],round_robin:[...]}, records in original input order. Include a concise interpretation and actual reproduction command in the result receipt. Compute; do not guess.'
    elif worker['project']=='workshop':
        case['transitions']=[{'id':f't{i}','from':rng.choice(list(TRANSITIONS)),'to':rng.choice(list(TRANSITIONS))} for i in range(20)]
        case['orders']=[{'id':f'wo{i}','title':rng.choice(['=SUM(A1)','normal','+calc','@formula']),'equipment':f'E{i%5}','priority':rng.randrange(1,6),'status':rng.choice(list(TRANSITIONS))} for i in range(40)]
        instruction='Audit this new work-order case against CONTRACT.md. evidence.json must contain transitions:[{id,allowed:boolean}], priority_counts:{"1":n,...,"5":n}, status_counts:{status:n for all five statuses}, and unsafe_csv_titles:integer counting titles that require formula escaping. Include actual programmatic checks and findings in the result receipt.'
    else:
        # Enumerate rather than randomly revisit the original six variants.
        # Each private worker gets >600K distinct board/clearance combinations.
        offset=int(hashlib.sha256(worker['id'].encode()).hexdigest()[:12],16)
        variant=(offset+sequence)%(121*121*41)
        case['pcb_w']=80+(variant%121)*.5
        case['pcb_d']=40+((variant//121)%121)*.5
        case['fit_clearance']=round(.1+(variant//(121*121))*.01,2)
        instruction='Inspect and actually export the provided base CAD source for this PCB size using OpenSCAD -D pcb_w=W -D pcb_d=D. Save a binary STL at deliverables/TASK/model.stl (substitute the current task ID). evidence.json must contain units:"mm", outer_x, outer_y, base_height:35, assembled_height:38, interior_x, interior_y, and clearance_review explaining this case\'s fit_clearance. Use /reference/src/base.scad or /reference/base.scad for review/operations work; coding workers may use their own repaired source. Do not claim structural or manufacturing qualification.'
    if worker['runtime']=='opencode':
        instruction+=' In addition, repair and develop the project implementation in your workspace to satisfy ALL executable interfaces in CONTRACT.md. Run the actual tests/exports. Retain passing work and fix specific failures rather than rewriting the project. Each newly accepted case should add a useful regression check or reproducible scenario.'
    elif worker['runtime']=='hermes':
        instruction+=' Your role is research/analysis/review. Use executable analysis when useful; do not implement an unrelated application or rewrite the reference project. Produce a source-grounded findings.md alongside the evidence, separating facts, measurements and assumptions.'
    else:
        instruction+=' Your role is workflow execution and evidence operations. Read the real inputs, run the actual commands, and save workflow.json with commands, observed outputs and artifact hashes. Do not substitute a promise to do the work for saved files.'
    case['instruction']=instruction
    return case

def verify_case(case,evidence,corpus):
    project=case['project']
    if project=='atlas':
        answers={r['id']:r for r in evidence['answers']}
        for q in case['questions']:
            eligible=[d for d in corpus if d['tenant']==q['tenant'] and d['asset_id']==q['asset_id'] and (q['as_of'] is None or d['valid_from']<=q['as_of'])]
            r=answers[q['id']]
            if not eligible:
                assert all(r.get(k) is None for k in ('answer_hours','doc_id','quote','sha256')),'Unavailable evidence must abstain'
                continue
            d=max(eligible,key=lambda x:x['version']);hours=int(d['body'].split('Service interval: ')[1].split(' hours')[0])
            assert r['answer_hours']==hours and r['doc_id']==d['doc_id'] and r['sha256']==d['sha256'],'Wrong answer, tenant or source revision'
            assert r['quote'] and r['quote'] in d['body'],'Ungrounded quote'
    elif project=='scheduler':
        for policy in ('fifo','sjf','round_robin'):
            expected=simulate(case['jobs'],policy,case['quantum']);actual=evidence['policies'][policy]
            assert len(actual)==len(expected),'Incomplete schedule'
            for a,b in zip(actual,expected):
                for k in ('id','start','finish','wait'):assert a[k]==b[k],f'{policy}: wrong {k} for {b["id"]}'
    elif project=='workshop':
        found={r['id']:r['allowed'] for r in evidence['transitions']}
        for row in case['transitions']:assert found[row['id']]==(row['to'] in TRANSITIONS[row['from']]),'Invalid lifecycle decision'
        for priority in range(1,6):assert evidence['priority_counts'][str(priority)]==sum(r['priority']==priority for r in case['orders'])
        for status in TRANSITIONS:assert evidence['status_counts'][status]==sum(r['status']==status for r in case['orders'])
        assert evidence['unsafe_csv_titles']==sum(r['title'].startswith(('=','+','-','@')) for r in case['orders'])
    else:
        for key,value in {'units':'mm','outer_x':case['pcb_w']+24,'outer_y':case['pcb_d']+24,'base_height':35,'assembled_height':38,'interior_x':case['pcb_w']+18,'interior_y':case['pcb_d']+18}.items():assert evidence[key]==value,f'Wrong {key}'
        assert evidence['clearance_review'],'Missing tolerance review'
    return True


def make(worker,sequence,corpus=None):
    if worker.get('root'):
        root=Path(worker['root']);assigned=root/'inputs'/f'job-{sequence:06d}.json'
        if assigned.exists():
            frozen=json.loads(assigned.read_text())
            if frozen.get('sequence')!=sequence or frozen.get('project')!=worker['project']:raise ValueError('Assigned case identity mismatch')
            return frozen
        config=root.parents[1]/'project-work-config.json'
        if config.exists() and json.loads(config.read_text()).get('enabled'):
            from project_work import generate
            return generate(worker,sequence,make_basic)
    return make_basic(worker,sequence,corpus)
