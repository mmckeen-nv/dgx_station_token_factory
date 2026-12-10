"""Bind a completed multi-radio worker study to the standard job publication."""
import hashlib
import json
from pathlib import Path
from tempfile import NamedTemporaryFile
import os


def seal(root, experiment, safe, normalize_checks):
    def digest(f):return hashlib.sha256(f.read_bytes()).hexdigest()
    def write(f,data):
        with NamedTemporaryFile(dir=f.parent,delete=False) as temp:
            temp.write(data);os.fchmod(temp.fileno(),0o644)
        os.replace(temp.name,f)
    def record(f):return {'path':str(f.relative_to(root)),'sha256':digest(f)}
    plan_file=safe(root,'network-plan/plan.json');plan=json.loads(plan_file.read_bytes());study=plan['placement_study']
    if experiment.get('worker')!='opencode-05' or experiment.get('task')!=root.name or not all(experiment.get(k) for k in ('question','substantive_change','limitations','assumptions')):
        raise ValueError('Supply the worker-authored research identity, question, change and limitations before sealing')
    if not isinstance(study['proposal_sha256'],str):
        raise ValueError('Missing executed proposal digest')
    source=[]
    for f in (root/'src').rglob('*.json'):
        checked=safe(root,str(f.relative_to(root)))
        if checked.stat().st_size<=65536 and digest(checked)==study['proposal_sha256']:
            source.append(checked)
    if not source:raise ValueError('Save the matching worker-authored proposal under src/')
    artifacts=[safe(root,'network-plan/'+name) for name in ('plan.json','links.json','receiver-rays.json','preview.png','index.html')]
    if digest(artifacts[1])!=plan['links_sha256']:raise ValueError('Trace changed before publication')
    # Only mechanically recomputable metadata is changed here.
    experiment['inputs']=[record(f) for f in (artifacts[0],artifacts[1])]
    experiment['sources']=[record(f) for f in source]
    write(root/'experiment.json',(json.dumps(experiment,indent=2)+'\n').encode())
    normalize_checks(root)
    write(root/'preview.png',artifacts[3].read_bytes())
    write(root/'index.html',b'<!doctype html><meta charset="utf-8"><title>Urban radio placement</title><meta http-equiv="refresh" content="0;url=network-plan/index.html"><a href="network-plan/index.html">Open the current 3D network study</a>')
    files = [*artifacts, *source]
    files.extend(safe(root,name) for name in ('report.md','README.md','experiment.json','execution.json','checks.csv','tests/test_research.py','preview.png','index.html'))
    manifest={'worker':'opencode-05','task':root.name,'mission':'Urban 6G network placement','entrypoint':'network-plan/index.html','title':experiment['question'],
              'artifacts':[record(f) for f in files]}
    write(root/'artifact-manifest.json',(json.dumps(manifest,indent=2)+'\n').encode())
    return {'task':root.name,'entrypoint':manifest['entrypoint'],'source':manifest['artifacts'][5]['path'],'plan_sha256':digest(plan_file)}
