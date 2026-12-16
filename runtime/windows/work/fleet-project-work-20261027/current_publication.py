"""Select live Windows worker evidence within the existing byte budget.

Only the publication index is reconciled. Native worker workspaces, catalog
objects and the configured retention/grace policy are managed by their owners.
"""
import heapq
import json
import os
import posixpath
import re
import stat
import time
from functools import lru_cache
from collections import deque
from pathlib import Path

JOB = 'job-900001'
WORKERS = Path('__DGX_STATE_ROOT__/workers')
TEXT = {'.html','.js','.mjs','.css','.gltf','.json'}
from html.parser import HTMLParser

RUNTIME_REF = re.compile(r"""(?:\b(?:fetch|loadJSON|import|importScripts|load|URL|Worker)\s*\(\s*|\bfrom\s+|\bimport\s+)["']([^"'\s]+)["']""")
CSS_REF = re.compile(r"""(?:url\(\s*|@import\s+)["']?([^'"\s)]+)""",re.I)


class Resources(HTMLParser):
    def __init__(self):
        super().__init__()
        self.refs=[]
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag in ('img','source','video','audio','script','iframe','image'):
            self.refs += [a[k] for k in ('src','poster','href') if a.get(k)]
        elif tag=='link' and set((a.get('rel') or '').split()) & {'stylesheet','modulepreload','preload','icon'}:
            if a.get('href'):self.refs.append(a['href'])
        if a.get('srcset'):
            self.refs.extend(item.strip().split()[0] for item in a['srcset'].split(',') if item.strip())


def dependencies(name,text):
    suffix=Path(name).suffix.lower()
    if suffix=='.gltf':
        try:
            gltf=json.loads(text)
            return [x['uri'] for k in ('buffers','images') for x in gltf.get(k,[]) if isinstance(x.get('uri'),str)]
        except (ValueError,KeyError,TypeError,AttributeError):return []
    if suffix=='.json':
        return []  # Raw filenames in a data record describe provenance, not renderer fetches.
    refs=RUNTIME_REF.findall(text)
    if suffix in ('.html','.css'):refs.extend(CSS_REF.findall(text))
    if suffix=='.html':
        parser=Resources();parser.feed(text);refs.extend(parser.refs)
    return refs


MAX_SIZE = 128*1024**2


STATION_STATE=Path('__DGX_SERVICE_ROOT__/state/workers.json')

@lru_cache(maxsize=2)
def worker_floors(mtime_ns):
    try:
        states=json.loads(STATION_STATE.read_text())
        return {worker:int(float(row['run_started_at'])*1e9) for worker,row in states.items() if row.get('run_started_at')}
    except (OSError,ValueError,TypeError,KeyError):
        return {}


def started_ns(worker):
    try:floor=worker_floors(STATION_STATE.stat().st_mtime_ns).get(worker,0)
    except OSError:floor=0
    path=WORKERS/worker/'state/workload-cycle.json'
    try:
        state=json.loads(path.read_text())
        if state.get('generation',0)>0:
            return max(floor,int(float(state['started'])*1e9))
    except (OSError,ValueError,TypeError,KeyError):
        pass
    return floor


class Inventory(dict):
    def __init__(self,root,allowed,skip,floor):
        super().__init__()
        self.root,self.allowed,self.skip,self.floor=root,allowed,skip,floor
        self.safe_parents={root}
    def include(self,name):
        if name in self:return True
        if not isinstance(name,str) or len(name)>2048:return False
        rel=Path(name)
        if rel.is_absolute() or rel.suffix.lower() not in self.allowed or any(
                p.startswith('.') or p in self.skip for p in rel.parts):return False
        path=self.root/rel
        try:
            parent=self.root
            for component in rel.parts[:-1]:
                parent/=component
                if parent not in self.safe_parents:
                    if not stat.S_ISDIR(parent.lstat().st_mode):return False
                    self.safe_parents.add(parent)
            return self.record(rel.as_posix(),path.lstat())
        except OSError:return False
    def record(self,name,info):
        if stat.S_ISREG(info.st_mode) and info.st_size<=MAX_SIZE and info.st_mtime_ns>=self.floor:
            self[name]=(info.st_mtime_ns,info.st_size);return True
        return False


def files_in(root,allowed,skip,floor):
    inventory=Inventory(root,allowed,skip,floor)
    # Long-running jobs can contain millions of testcase shards across hundreds
    # of prior turns. Walk the recent frontier. Explicit evidence and recursive
    # viewer dependencies are resolved by exact path independently of this scan.
    folders=deque([(root,0)])
    visited=0
    while folders and visited<32:
        folder,depth=folders.popleft()
        if folder.is_symlink():continue
        visited+=1
        children=[];recent=[]
        try:
            with os.scandir(folder) as entries:
                for entry in entries:
                    if entry.name.startswith('.') or entry.name in skip:continue
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            if depth<3:children.append((entry.stat(follow_symlinks=False).st_mtime_ns,entry.path))
                        elif entry.is_file(follow_symlinks=False) and Path(entry.name).suffix.lower() in allowed:
                            info=entry.stat(follow_symlinks=False)
                            if info.st_size<=MAX_SIZE and info.st_mtime_ns>=floor:
                                item=(info.st_mtime_ns,entry.name,info.st_size)
                                if len(recent)<192:heapq.heappush(recent,item)
                                elif item>recent[0]:heapq.heapreplace(recent,item)
                    except OSError:continue
        except OSError:continue
        prefix=folder.relative_to(root)
        for mtime,name,size in recent:inventory[(prefix/name).as_posix()]=(mtime,size)
        for _,sub in heapq.nlargest(12 if depth==0 else 3,children):
            folders.append((Path(sub),depth+1))
    return inventory


def choose(root,inventory,limit):
    def discover(name):
        return inventory.include(name) if isinstance(inventory,Inventory) else name in inventory
    manifest={}
    discover('artifact-manifest.json')
    if inventory.get('artifact-manifest.json',(0,2**30))[1] < 1024**2:
        try:manifest=json.loads((root/'artifact-manifest.json').read_text())
        except (OSError,TypeError,ValueError):pass
    if not isinstance(manifest,dict):manifest={}
    entry=manifest.get('entrypoint','')
    if not isinstance(entry,str):entry=''
    entry=posixpath.normpath(entry)
    selected={};size=0;unfitted=[]
    def add(name):
        nonlocal size
        if name in selected:return True
        info=inventory.get(name)
        if info is None or size+info[1]>limit:return False
        selected[name]=info;size+=info[1];return True
    # Resolve the declared viewer and its offline resource dependencies before
    # optional reports. Assets reached via a dynamic loader are ranked below.
    queue=deque([entry,'index.html','experiment.json','artifact-manifest.json','run-complete.json','HANDOFF.md','RESEARCH_PLAN.md',
                 'preview.png','operator-presentation/current-viewer-publication.json'])
    # A worker may finish its native review before writing a general manifest.
    # Keep that review together with its matched inputs and linked study.
    for folder in ('network-plan','design-review','quantum-review'):
        viewer = folder+'/index.html'
        if discover(viewer):
            queue.extend([viewer,folder+'/preview.png'])
            if folder=='network-plan':
                queue.extend([folder+'/plan.json', folder+'/links.json',
                              folder+'/receiver-rays.json', 'ray-paths.html'])
    seen=set()
    while queue:
        name=queue.popleft()
        if name in seen or not discover(name):continue
        seen.add(name)
        if not add(name):
            unfitted.append(name);continue
        if name=='artifact-manifest.json' or Path(name).suffix.lower() not in TEXT or inventory[name][1]>3*1024**2:
            continue
        try:text=(root/name).read_text(errors='replace')
        except OSError:continue
        for ref in dependencies(name,text):
            ref=ref.split('?',1)[0].split('#',1)[0]
            if not ref or len(ref)>2048 or ref.startswith(('/','data:','http:','https:','blob:')):continue
            relative=posixpath.normpath(posixpath.join(posixpath.dirname(name),ref))
            if discover(relative):queue.append(relative)
            elif discover(ref):queue.append(ref)
    evidence=manifest.get('evidence_sha256',{})
    if not isinstance(evidence,dict):evidence={}
    declared=manifest.get('artifacts',[])
    if not isinstance(declared,list):declared=[]
    def known(names):
        return {w for n in names if isinstance(n,str) and discover(w:=posixpath.normpath(n))}
    evidence=known(evidence)
    declared=known(x.get('path') if isinstance(x,dict) else x for x in declared)
    recent=lambda name:(inventory[name][0],name)
    # Cap broad generated inventories while keeping the actual current render.
    # A compact, explicit evidence list is retained in full where it fits.
    if len(evidence)<=32:
        for name in sorted(evidence,key=recent,reverse=True):add(name)
    # Keep headroom for the next publication. Required viewer dependencies and
    # compact explicit evidence may use the full policy limit above.
    limit=min(limit,size+128*1024**2)
    for group,cap in [(evidence,256),(set(n for n in inventory if n.startswith('assets/')),384),(declared,192)]:
        for name in heapq.nlargest(cap,group,key=recent):add(name)
    for extensions in [{'.json','.csv','.tsv','.jsonl'},{'.stl','.step','.fcstd','.dxf','.obj','.glb'},
                       {'.png','.webp','.svg','.jpg','.pdf'},{'.cpp','.py','.js','.mjs','.scad','.md','.txt'}]:
        subset=(n for n in inventory if Path(n).suffix.lower() in extensions)
        for name in heapq.nlargest(32,subset,key=recent):add(name)
    return selected,unfitted,manifest


def reconcile(catalog,worker,root,allowed,skip,policy):
    floor=started_ns(worker)
    try:identity=root.stat().st_ino
    except FileNotFoundError:identity=None
    records=files_in(root,allowed,skip,floor) if identity is not None else {}
    selected,missing,manifest=choose(root,records,policy['worker_published_bytes'])
    with catalog.lock,catalog.db:
        before={name:(mtime,size) for name,mtime,size in catalog.db.execute(
            'SELECT c.path,a.mtime_ns,a.size FROM current_artifacts c JOIN artifacts a ON a.id=c.id WHERE c.worker=? AND c.task=?',(worker,JOB))}
        catalog.db.execute('DELETE FROM current_artifacts WHERE worker=? AND task!=?',(worker,JOB))
        remove=before.keys()-selected.keys()
        catalog.db.executemany('DELETE FROM current_artifacts WHERE worker=? AND task=? AND path=?',
                               ((worker,JOB,name) for name in remove))
        catalog.db.execute('INSERT OR REPLACE INTO tasks VALUES (?,?,?,?,?,?)',
            (worker,JOB,str(manifest.get('title',worker))[:300],str(manifest.get('summary',''))[:3000],'in_progress',
             time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime())))
    # Compare sizes against the selected replacement set, not the order the OS
    # happens to enumerate files. Publish shrinking replacements first.
    changed=[n for n,info in selected.items() if info!=before.get(n)]
    changed.sort(key=lambda n:selected[n][1]-before.get(n,(0,0))[1] >= 0)
    for name in changed:
        try:
            if root.stat().st_ino!=identity:break
            with catalog.lock,catalog.db:
                catalog.publish(worker,JOB,root,root/name)
        except (FileNotFoundError,PermissionError):
            continue
    if missing:
        return f'Current viewer dependencies exceed the {policy["worker_published_bytes"]//1024**2} MiB budget: '+', '.join(missing[:3])
    return None
