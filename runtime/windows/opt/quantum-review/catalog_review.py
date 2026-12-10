"""Index this small review atomically using the site's normal immutable publisher."""
import argparse
import json
from pathlib import Path
import sys


def publish(site):
    if site == 'station':
        root = Path('__DGX_SERVICE_ROOT__')
        source = root/'source/snapshot/work/fleet-project-work-20261027'
        fleet, store = root/'fleet', root/'outputs/catalog'
        job = Path('__DGX_STATE_ROOT__/workers/windows-02/workspace/deliverables/job-900001')
    else:
        root = Path('__DGX_LINUX_HOME__/work')
        source = root/'fleet-project-work-20261027'
        fleet, store = root/'autonomous-fleet-20261027', source/'published'
        job = root/'windows-fleet-20261030/workers/windows-02/workspace/deliverables/job-000000'
    sys.path.insert(0, str(source))
    from artifact_service import Catalog
    catalog = Catalog(fleet,store)
    out = job/'quantum-review'
    if out.is_symlink() or not out.is_dir():
        raise ValueError("Missing review directory")
    # Referenced raw files accompany the HTML; the primary index is committed last.
    paths = [f for f in out.iterdir() if f.suffix in ('.json','.txt') and not f.is_symlink()]
    with catalog.db:
        catalog.db.execute('BEGIN IMMEDIATE')
        for p in [*paths,out/'preview.png',out/'index.html']:
            if p.stat().st_size > 4*1024**2:raise ValueError('Unexpected review file size')
            catalog.publish('windows-02',job.name,job,p)
    print(json.dumps({'site':site,'task':job.name,'files':len(paths)+2}))


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('site',choices=['linux','station'])
    publish(parser.parse_args().site)
