"""Select a complete worker review and its own poster from the immutable catalog."""
from functools import lru_cache
from pathlib import Path
import re

REVIEWS = {'opencode-05': 'network-plan', 'openclaw-06': 'design-review', 'windows-02': 'quantum-review'}


@lru_cache(maxsize=128)
def bindings(object_path):
    # Catalog object paths are content-addressed. Only read the front of the HTML.
    with Path(object_path).open('rb') as stream:
        header = stream.read(8192).decode('utf-8', errors='replace')
    return dict(re.findall(r'<meta name="(swarm-output-preview|radio-links|radio-plan)" content="([a-f0-9]{64})"', header))


def info(row):
    identity, path, kind, saved_at, task = row[:5]
    return {'url':'/api/preview/'+identity, 'path':path, 'kind':kind, 'task':task, 'saved_at':saved_at}


def select(catalog, worker, rows):
    folder = REVIEWS.get(worker)
    if not folder:
        return None
    by_task = {}
    for row in rows:
        by_task.setdefault(row[4], {})[row[1]] = row
    for task in sorted(by_task, reverse=True):
        files = by_task[task]
        index = files.get(folder+'/index.html')
        picture = files.get(folder+'/preview.png')
        if not (index and index[2]=='html' and picture and picture[2]=='image'):
            continue
        try:
            hashes = bindings(str(catalog.asset(index[0])[0]))
            if hashes.get('swarm-output-preview') != picture[6]:
                continue
            if worker=='opencode-05' and any(
                not (row:=files.get(folder+'/'+path)) or row[6]!=hashes.get(key)
                for path,key in [('links.json','radio-links'), ('plan.json','radio-plan')]):
                continue
            if catalog.html_ready(index[0]):
                return {**info(index), 'thumbnail':info(picture)}
        except (OSError, ValueError, KeyError):
            continue
    # Older radio publications used a standalone propagation viewer at the root.
    if worker=='opencode-05':
        for task in sorted(by_task, reverse=True):
            files=by_task[task]
            index=files.get('index.html')
            if index and index[2]=='html' and catalog.html_ready(index[0]):
                result=info(index)
                if (poster:=files.get('preview.png')) and poster[2]=='image':
                    result['thumbnail']=info(poster)
                return result
    return None


def custom_layout(worker, path, document):
    return (worker in REVIEWS and path == REVIEWS[worker]+'/index.html'
            or worker=='ubuntu-03' and 'id="esol-reader"' in document)
