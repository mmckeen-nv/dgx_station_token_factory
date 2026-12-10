"""Bound the AEC live index; preserve immutable history and guest source files.

Caller owns one short SQLite write transaction. Pointer backups are sufficient
to restore the exact index rows. This does not remove artifacts or object bytes.
"""
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import time
import uuid

WORKER = 'ubuntu-01'
REVISION = re.compile(r'^models/([A-Za-z0-9][A-Za-z0-9_-]{0,79})/revisions/([^/]+)/[^/].*$')

def revision(path):
    match = REVISION.fullmatch(path)
    return match.groups() if match and match[2] not in ('.', '..') else None

def plan(catalog, task):
    row = catalog.db.execute('select title from tasks where worker=? and task=?', (WORKER,task)).fetchone()
    if not row or row[0] != 'aec-current':
        raise ValueError('Retention is restricted to the persistent AEC task')
    row = catalog.db.execute('select id from current_artifacts where worker=? and task=? and path=?', (WORKER,task,'data/portfolio.json')).fetchone()
    if not row:
        raise ValueError('Cannot prune AEC without its current portfolio')
    file,_,size,_ = catalog.asset(row[0])
    if size > 4*1024*1024 or not file.is_file() or file.stat().st_size != size:
        raise ValueError('Invalid portfolio object')
    raw=file.read_bytes()
    if hashlib.sha256(raw).hexdigest() != file.name:
        raise ValueError('Portfolio object integrity failure')
    portfolio=json.loads(raw)
    projects=portfolio.get('projects')
    if not isinstance(projects,list) or not projects:
        raise ValueError('Missing AEC projects')
    keep=set()
    for project in projects:
        key=project.get('key')
        inventory=project.get('inventory')
        if not isinstance(key,str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,79}',key) or not isinstance(inventory,list):
            raise ValueError('Invalid project inventory')
        for item in inventory:
            name=item.get('file') if isinstance(item,dict) else None
            if not isinstance(name,str) or name.startswith('/') or any(x in ('.','..') for x in name.split('/')):
                raise ValueError('Invalid inventory path')
            rev=revision('models/'+key+'/'+name)
            if rev:keep.add(rev)
    # A last-complete render head can predate an incomplete current portfolio.
    if catalog.db.execute("select 1 from sqlite_master where type='table' and name='aec_render_heads'").fetchone():
        for (raw,) in catalog.db.execute('select b.manifest from aec_render_heads h join render_bundles b on b.id=h.bundle where h.worker=? and h.task=?',(WORKER,task)):
            if len(raw)>4*1024*1024:raise ValueError('Unexpected unbounded AEC render head')
            for path in json.loads(raw):
                rev=revision(path)
                if rev:keep.add(rev)
    rows=catalog.db.execute('select c.path,c.id,a.size,a.mtime_ns from current_artifacts c join artifacts a on a.id=c.id where c.worker=? and c.task=? and c.path like ?', (WORKER,task,'models/%/revisions/%')).fetchall()
    newest={}
    for path,_,_,mtime in rows:
        rev=revision(path)
        if rev:newest[rev]=max(newest.get(rev,0),mtime)
    for key in {r[0] for r in newest}:
        keep.update(sorted((r for r in newest if r[0]==key),key=lambda r:(newest[r],r),reverse=True)[:3])
    remove=[(WORKER,task,path,identity) for path,identity,_,_ in rows if revision(path) and revision(path) not in keep]
    reclaim=sum(size for path,_,size,_ in rows if revision(path) and revision(path) not in keep)
    return {'worker':WORKER,'task':task,'removed_pointers':len(remove),'live_quota_bytes_released':reclaim,'retained_revisions':[list(x) for x in sorted(keep)],'rows':remove}

def prune(catalog, task, backup_root, dry_run=False):
    if not dry_run and not catalog.db.in_transaction:
        raise RuntimeError('AEC retention requires an owned write transaction')
    result=plan(catalog,task)
    rows=result.pop('rows')
    if dry_run or not rows:
        return result
    backup_root=Path(backup_root);backup_root.mkdir(parents=True,exist_ok=True)
    target=backup_root/(time.strftime('%Y%m%dT%H%M%SZ',time.gmtime())+'-'+uuid.uuid4().hex+'.json.gz')
    payload={'format':'aec-current-pointer-backup-v1','created_at':time.time(),'scope':'current_artifacts only; artifacts and objects unchanged','report':result,'rows':rows}
    with target.open('xb') as stream:
        stream.write(gzip.compress(json.dumps(payload,separators=(',',':')).encode(),compresslevel=3));stream.flush();os.fsync(stream.fileno())
    catalog.db.executemany('delete from current_artifacts where worker=? and task=? and path=? and id=?',rows)
    result['backup']=str(target)
    return result
