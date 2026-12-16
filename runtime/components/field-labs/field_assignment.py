"""Standard worker commissions. Only the supervisor reads this module."""
from pathlib import Path
import hashlib,json
TITLES={'opencode-01':'Rail Dispatch','opencode-02':'Warehouse Robotics','opencode-04':'Engineering Change Review','hermes-07':'Production Debugging'}
CONTRACTS={
'opencode-01':"""Create dispatch.py with def dispatch(trains, closure) returning a list of all integer train IDs, once each, in departure priority order. Each train is a dict with id, due, ready, dwell (minutes), riders, connection (minute cutoff). closure is (platform_index, start, end). Choose your own algorithm to reduce passenger delay vs scheduled order under the blocked platform and late arrivals. Synthetic two-platform terminal, one shared exit with four-minute separation. The runner assigns the earliest feasible platform and checks all moves. Inspect rail() for exact rules.""",
'opencode-02':"""Write planner.cpp using C++17, standard library only. Minimize makespan against round robin. Read stdin integer N then N lines of four integers: order_id aisle quantity due_time. Print exactly N lines of two integers: order_id robot_id. Use each order once. Robots numbered 0 to 3. Each has its own lane, returns to the shared junction, pays a 26s recharge when 64m depleted. Distance is 2*aisle+4 m, 1 m/s plus two seconds per item. Gate headway 2s, one packer 2+quantity seconds. Inspect warehouse() for exact replay. The runner compiles your source and enforces inventory and collision checks.""",
'opencode-04':"""Build a retrieval function retrieve.py, def retrieve(question, docs), returning the single best integer page number or None for insufficient evidence. docs is a list of dicts with page, model, part, rev, low, high, action, notice, state. Read service-manual.json. Build an index or ranking method matching product, component, serial range and current release. Questions like 'What is the current relay action for K2 serial 1002?' require exact citations. The runner generates the answer only from the passage you retrieve. Rehearse uncovered serials and obsolete documents. This is a simulated technical manual, no external lookups.""",
'hermes-07':"""Diagnose the SQLite order regression. The initial orders.py process(db, events) mishandles conflicting retries and executes excessive reads. Reproduce with test before editing. Patch orders.py, preserving the interface. Persist the first event per ID across calls, ignore duplicate IDs including conflicting retries, commit and return the aggregate quantity by SKU across all saved rows. Target <=10 SQL reads across three phases combined. Add test_orders.py with a regression test and run it. Inspect debug() for replay and latency instrumentation. Keep original.py intact."""}
def brief(ident,task,run,tools):
    root='/workspace/deliverables/'+task
    command=f'python3 {tools}/field.py {ident} {task} {run}'
    return f"""Your only assignment is {TITLES[ident]}. This replaces the older workspace project. Use your real terminal and file tools now. Work only in {root}. On a new run execute immediately:
{command} init
This creates the starter and publishes the measured baseline. If experiment.json already has this run ID, resume from it and your existing code.
{CONTRACTS[ident]}
Write your own implementation in {root}. Use Python standard library unless C++ requested. Do not modify the benchmark, fabricate results, hardcode answers or write a viewer. Run
{command} test
Inspect the six matched replays, fix failures and improve your implementation. Then you MUST run
{command} publish
It writes the visual output and completion receipts. Conclude with one measured observation. Stop after verified publication. The supervisor creates another scenario after two minutes. Prioritize a runnable first attempt in the first five tool calls."""
def verify(w,task,case):
    root=w['root']/'workspace/deliverables'/task
    def read(f):
        p=root/f
        if p.is_symlink() or not p.is_file() or p.stat().st_size>2000000:raise ValueError('Missing or invalid '+f)
        return p.read_bytes()
    m=json.loads(read('artifact-manifest.json'))
    if m['worker']!=w['id'] or m['task']!=task or m['entrypoint']!='index.html':raise ValueError('Wrong publication identity')
    exp=json.loads(read('experiment.json'))
    expected={'hermes-07':'orders.py','opencode-01':'dispatch.py','opencode-02':'planner.cpp','opencode-04':'retrieve.py'}[w['id']]
    if exp['run']!=case['run'] or exp['stage']!='Verified' or len(exp['runs'])!=6 or exp['source']!=expected:raise ValueError('Run field.py publish after testing')
    files={row['path']:row['sha256'] for row in m['artifacts']}
    for name in (expected,'index.html','result.json','experiment.json'):
        if files[name]!=hashlib.sha256(read(name)).hexdigest():raise ValueError('Publication stale. Run publish again.')
    if files[expected]!=exp['source_hash']:raise ValueError('Source changed after evaluation')
    return {'benchmark':TITLES[w['id']],'task':task,'sha256':files['result.json']}
