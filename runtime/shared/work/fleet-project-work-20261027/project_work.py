"""Substantial agent project releases with host-checked functional evidence."""
import hashlib,json,pathlib,struct,subprocess,math
TITLES={'scheduler':'Service capacity planning laboratory','atlas':'Maintenance knowledge workbench','workshop':'Workshop operations application','fieldbox':'Parametric field sensor enclosure release'}
def generate(w,sequence,basic):
 project=w['project'];count=3 if project=='fieldbox' else 12
 scenarios=[]
 for i in range(count):
  c=basic({**w,'root':None,'id':w['id']+'-project'},sequence*100+i)
  c={k:v for k,v in c.items() if k not in ('instruction','purpose')};c['case_id']=f'v{i+1:02d}';scenarios.append(c)
 deliverables={
 'scheduler':'Build a reusable Python scheduling simulator and a capacity-planning study. Compare FIFO/SJF/round-robin over the supplied scenarios and an additional load/arrival/quantum sweep. Deliver latency/fairness/throughput tables, at least two readable charts, a recommendation with limitations, and regression tests. Explain workload assumptions and starvation. Provide an HTML results explorer that works locally.',
 'atlas':'Build a usable maintenance knowledge retrieval workbench over the provided corpus. Implement tenant/date-safe retrieval, grounded citations and abstention; evaluate all supplied question sets and additional adversarial questions. Deliver an HTML browsing/search interface with source excerpts, an evaluation table, failure analysis, and tests covering tenant leakage, revisions, dates and absent answers. Never fabricate external research or sources.',
 'workshop':'Develop a usable workshop operations application with a SQLite persistence layer, work-order lifecycle validation, priority/status filtering and safe CSV export. Include a locally runnable UI and documented launch command. Use the supplied scenarios as a regression suite; add persistence, invalid-transition and formula-injection tests. Deliver an HTML user guide/demo, screenshots or diagrams, and a candid test report.',
 'fieldbox':'Develop a parametric field sensor enclosure release for the three PCB variants. Reuse the reference SCAD assembly/base/lid/params as a starting point. Export actual binary base.stl, lid.stl and assembly.stl for every variant under variants/v01/, variants/v02/, variants/v03/. Publish assembly.stl at the task root for the main 3D preview, two actual PNG renders, editable SCAD source, a dimension/clearance table, assembly instructions and design tradeoffs. Check dimensions, fit assumptions, mesh exports and parameter changes. Do not claim manufacturing/structural qualification.'}[project]
 interface='' if project=='fieldbox' else 'Publish src/solution.py exposing solve(case, corpus) -> evidence dict. It must implement the evidence schema for the matching project in the supplied scenarios: scheduling policies with id/start/finish/wait; atlas answers with id/answer_hours/doc_id/quote/sha256; workshop transitions, priority_counts, status_counts, unsafe_csv_titles. The host will execute this function against withheld scenarios in your sandbox. Add any supporting modules under src/ and use Python standard library for this interface. The corpus is a list of parsed records (empty outside atlas).'
 return {'schema_version':2,'kind':'project-release','project':project,'sequence':sequence,'title':TITLES[project]+' — '+w['id'],'scenarios':scenarios,'milestones':['scope and implementation plan','working prototype and saved source','scenario suite and independent measurements','failure analysis and improvements','user-facing reports and visual artifacts','reproducible release and final validation'],'instruction':f'''PROJECT RELEASE: {TITLES[project]}
{deliverables}
{interface}
This is a sustained multi-turn project, not a single answer or tiny evidence case. Preserve and improve existing useful implementation; do not rewrite the whole project on each continuation. Work through the milestones with concrete artifacts and actual tests. There is no minimum waiting time and no credit for padding.
Publish ALL user-viewable work beneath deliverables/TASK/. Required common files:
- README.md: user-facing outcome, how to run/use it, artifact guide, limitations and reproduction steps.
- report.md: substantive findings, measurements, decisions, failures and remaining limitations.
- plan.json: milestones with IDs, descriptions, statuses and artifact paths. Keep statuses truthful.
- artifact-manifest.json: {{"title":"...","summary":"...","artifacts":[{{"path":"report.md","label":"...","kind":"report"}}]}}. Paths must be relative to this task folder; include source, reports, tests and visual outputs.
- tests/results.json: actual reproduction commands and observations, including failing checks. Save runnable tests/source, not just a success claim.
- evidence.json: {{"scenarios":[{{"case_id":"v01","evidence":{{...}}}},...]}} covering EVERY supplied scenario. Each nested evidence follows the project schema above; CAD nested evidence includes units, outer_x/outer_y, base_height=35, assembled_height=38, interior_x/interior_y and clearance_review. Compute using actual inputs.
- result.json: current task ID, findings and artifact paths; progress.json with completed work and next action.
Also retain findings.md for Hermes or workflow.json for OpenClaw. Those role receipts do not replace the common deliverables.
All outputs are visible to the user as drafts as you save them. Publish no secrets, credentials or private environment files. HTML previews are isolated and may not access the network. Include source and static assets locally. Use actual OpenSCAD exports for CAD; do not substitute text named .stl or a fake render. Completion requires independent host checks of the full project release. Continue the same project until validation passes. Save checkpoints as you go.'''}

def mesh_bounds(path):
 raw=path.read_bytes()
 if len(raw)<84:raise ValueError('STL too short')
 count=struct.unpack_from('<I',raw,80)[0]
 if not count or len(raw)!=84+count*50:raise ValueError('Expected complete binary STL')
 lo=[math.inf]*3;hi=[-math.inf]*3
 for i in range(count):
  vals=struct.unpack_from('<9f',raw,84+i*50+12)
  for j,x in enumerate(vals):
   if not math.isfinite(x):raise ValueError('Nonfinite mesh')
   k=j%3;lo[k]=min(lo[k],x);hi[k]=max(hi[k],x)
 if any(b<=a for a,b in zip(lo,hi)):raise ValueError('Empty mesh bounds')
 return lo,hi

def safe_file(root,relative):
 p=pathlib.PurePosixPath(relative)
 if p.is_absolute() or '..' in p.parts:raise ValueError('Artifact path escapes release')
 target=root/p
 if any(x.is_symlink() for x in [target,*list(target.parents)[:len(p.parts)]]):raise ValueError('Symlink artifact forbidden')
 if not target.is_file():raise FileNotFoundError(str(target))
 return target

def validate(w,task,case,verify_basic,basic):
 root=w['root']/'workspace/deliverables'/task
 result=json.loads(safe_file(root,'result.json').read_text())
 if not isinstance(result,dict) or result.get('task',result.get('task_id'))!=task:raise ValueError('Release receipt must identify current task')
 for name,minimum in [('README.md',400),('report.md',1200)]:
  if len(safe_file(root,name).read_text())<minimum:raise FileNotFoundError('Missing substantive '+name)
 plan=json.loads(safe_file(root,'plan.json').read_text());items=plan.get('milestones',[]) if isinstance(plan,dict) else plan
 if len(items)<5 or any(m.get('status') not in ('done','complete','completed') for m in items):raise FileNotFoundError('Release milestones are incomplete')
 manifest=json.loads(safe_file(root,'artifact-manifest.json').read_text());artifacts=manifest.get('artifacts',[])
 if len(artifacts)<6 or not manifest.get('summary'):raise FileNotFoundError('Publish a useful artifact guide')
 for item in artifacts:safe_file(root,item['path'])
 tests=json.loads(safe_file(root,'tests/results.json').read_text())
 if not isinstance(tests,dict) or not tests.get('commands') or not tests.get('observations'):raise FileNotFoundError('Missing actual test commands/observations')
 if w['runtime']=='hermes' and len(safe_file(root,'findings.md').read_text())<100:raise ValueError('Missing analyst findings')
 if w['runtime']=='openclaw' and not json.loads(safe_file(root,'workflow.json').read_text()):raise ValueError('Missing workflow evidence')
 corpus=[json.loads(l) for l in (w['root']/'inputs/corpus.jsonl').read_text().splitlines()] if w['project']=='atlas' else []
 evidence=json.loads(safe_file(root,'evidence.json').read_text());found={x['case_id']:x['evidence'] for x in evidence['scenarios']}
 for scenario in case['scenarios']:verify_basic(scenario,found[scenario['case_id']],corpus)
 if w['project']=='fieldbox':
  png=[p for p in root.rglob('*.png') if p.is_file() and not p.is_symlink()]
  if len(png)<2 or any(not p.read_bytes().startswith(b'\x89PNG\r\n\x1a\n') for p in png):raise FileNotFoundError('Publish two actual PNG renders')
  source=list((root/'src').glob('*.scad'))
  if not source:raise FileNotFoundError('Publish editable src/*.scad')
  for scenario in case['scenarios']:
   for part in ('base','lid','assembly'):
    lo,hi=mesh_bounds(safe_file(root,f'variants/{scenario["case_id"]}/{part}.stl'))
    if part=='base':
     expected=[scenario['pcb_w']+24,scenario['pcb_d']+24,35]
     if any(abs(a)>0.01 for a in lo) or any(abs(a-b)>0.01 for a,b in zip(hi,expected)):raise ValueError('Variant base mesh dimensions do not match scenario')
  mesh_bounds(safe_file(root,'assembly.stl'))
 else:
  safe_file(root,'src/solution.py');safe_file(root,'index.html')
  held=[{k:v for k,v in basic({**w,'root':None,'id':w['id']+'-heldout-release'},case['sequence']*100+i).items() if k not in ('instruction','purpose')} for i in range(6)]
  payload=json.dumps({'cases':held,'corpus':corpus})
  script="import importlib.util,json,sys\nsys.path.insert(0,"+repr('/workspace/deliverables/'+task+'/src')+")\ns=importlib.util.spec_from_file_location('release_solution',"+repr('/workspace/deliverables/'+task+'/src/solution.py')+");m=importlib.util.module_from_spec(s);s.loader.exec_module(m)\np=json.loads("+repr(payload)+")\nprint('PROJECT_CHECK:'+json.dumps([m.solve(c,p['corpus']) for c in p['cases']]))\n"
  run=subprocess.run(['docker','exec','-i',w['container'],'/opt/hermes/.venv/bin/python','-'],input=script,text=True,capture_output=True,timeout=120)
  lines=[l for l in run.stdout.splitlines() if l.startswith('PROJECT_CHECK:')]
  if run.returncode or not lines:raise ValueError('Runnable release failed withheld functional check: '+run.stderr[-1200:])
  answers=json.loads(lines[-1].split(':',1)[1])
  if len(answers)!=len(held):raise ValueError('Withheld result count mismatch')
  for scenario,answer in zip(held,answers):verify_basic(scenario,answer,corpus)
 return {'case_verified':True,'project_release':True,'scenarios_verified':len(case['scenarios']),'withheld_checks':0 if w['project']=='fieldbox' else 6,'human_domain_release':'not implied'}
