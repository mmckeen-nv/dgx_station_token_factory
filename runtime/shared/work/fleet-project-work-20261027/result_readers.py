"""Read immutable, same-publication evidence for basic worker reports."""
from functools import lru_cache
from pathlib import Path
import html
import json
import posixpath
import re
import urllib.parse

import result_models as models

ROOT=Path(__file__).resolve().parent
# Match narrowly so later experiments with a different interface keep their own UI.
FORMATS={
    'hermes-07':[('Concurrent Operations',30000,'Concurrent operations','Transaction latency',models.latency)],
    'opencode-03':[('Temporal As-of Index - Service Intervals',14000,'Historical retrieval','Service interval history',models.intervals)],
    'hermes-09':[('Capacity Engineering - Multi-resource Study',20000,'Capacity engineering','Queue performance by seed',models.capacity)],
    'openclaw-03':[('DAG Replay',900000,'Experiment operations','Recovery journal',models.journal)],
    'opencode-06':[('Experiment Pipeline job-',24000,'Experiment pipelines','Cache recovery',models.pipeline),
                   ('minority-mechanism probe',2000000,'Experiment pipelines','Minority membership',models.membership)],
    'openclaw-01':[('Incremental Corpus Ingestion Workbench',1000000,'Corpus engineering','Experiment records',models.corpus)],
    'windows-06':[('Periodic Gaussian Anisotropic Diffusion Anisotropy Ratio',14000,'Diffusion systems','Diffusion energy decay',models.diffusion)]}


def format_for(worker, path, size, prefix):
    for signature, limit, section, title, adapter in FORMATS.get(worker,[]):
        if size<=limit and signature in prefix and (path=='index.html' or (adapter==models.corpus and path=='site/index.html') or (adapter==models.diffusion and path.startswith('experiments/') and path.endswith('.html'))):
            return section,title,adapter


@lru_cache(maxsize=256)
def prefix(path):
    with Path(path).open('rb') as stream:
        return stream.read(8192).decode(errors='replace')


def mark(catalog, worker, entry):
    p=entry.get('preview') or {}
    if worker not in FORMATS or p.get('kind')!='html':
        return
    try:
        file,_,size,_=catalog.asset(p['url'].split('/')[-1])
        if format_for(worker,p['path'],size,prefix(file)):
            entry['result_reader']=True
    except (KeyError,ValueError,OSError):
        pass


@lru_cache(maxsize=1)
def assets():
    vendor=ROOT/'basic-table-vendor'
    def script(p):
        return p.read_text().split('//# sourceMappingURL=')[0]
    return ((ROOT/'result_reader.html').read_text()
            .replace('/* TABLE_STYLE */',(vendor/'style.css').read_text())
            .replace('/* TABLE_LIBRARY */',script(vendor/'simple-datatables.js'))
            .replace('/* CHART_LIBRARY */',script(vendor/'chart-4.5.1.js')))


@lru_cache(maxsize=32)
def project(catalog, bundle, name, identity, section, title, adapter):
    with catalog.lock:
        row=catalog.db.execute('select task,manifest from render_bundles where id=?',(bundle,)).fetchone()
        task,paths=row[0],json.loads(row[1])
        file=catalog.asset(identity)[0]
    budget=24*1024*1024
    def read(path):
        nonlocal budget
        with catalog.lock:
            file,_,size,_=catalog.asset(paths[path])
        if size>1_500_000 or size>budget:
            raise ValueError('Evidence exceeds supported report size')
        budget-=size
        return json.loads(file.read_bytes())
    views=adapter(read,paths,name,file.read_text(errors='replace'))
    if not views or any(not v['rows'] for v in views):
        raise ValueError('No finished measurements')
    for v in views:
        v['sources']=[{'label':p,'href':urllib.parse.quote(posixpath.relpath(p,posixpath.dirname(name) or '.'),safe='/')} for p in v['sources'] if p in paths]
    return json.dumps(dict(section=section,title=title,task=task,views=views),separators=(',',':'),allow_nan=False,ensure_ascii=True).replace('<','\\u003c')


def present(catalog,bundle,worker,name,text):
    fmt=format_for(worker,name,len(text),text[:8192])
    if not fmt:
        return text
    try:
        with catalog.lock:
            raw=catalog.db.execute('select manifest from render_bundles where id=?',(bundle,)).fetchone()[0]
            identity=json.loads(raw)[name]
        data=project(catalog,bundle,name,identity,*fmt)
        return assets().replace('<!-- PAGE_TITLE -->',html.escape(fmt[1])).replace('/* WORKER_DATA */',data)
    except (ValueError,TypeError,KeyError,IndexError,OSError,ArithmeticError):
        # A newer author-defined schema must remain usable through its native view.
        return text
