"""Commit a complete radio plan into the Station catalog when a search finishes."""
from pathlib import Path
import re
import sys

ROOT = Path('__DGX_SERVICE_ROOT__')
sys.path.insert(0,str(ROOT/'source/snapshot/work/fleet-project-work-20261027'))
from artifact_service import Catalog


def publish():
    cat=Catalog(ROOT/'fleet',ROOT/'outputs/catalog')
    worker, task='opencode-05','job-900001'
    job=cat.fleet/'workers'/worker/'workspace/deliverables'/task
    folder=job/'network-plan'
    if folder.is_symlink():
        raise ValueError('Expected the worker network directory')
    names=('links.json','plan.json','preview.png','index.html')
    required=dict(zip(names[:3],('radio-links','radio-plan','swarm-output-preview')))
    for n in names:
        if (folder/n).is_symlink() or (folder/n).stat().st_size>12*1024**2:
            raise ValueError('Invalid network publication')
    with cat.db:
        cat.db.execute('BEGIN IMMEDIATE')
        # Use the IDs actually inserted by the normal publisher, including when a
        # writer is completing another search concurrently with this notification.
        aerial=job/'imagery/boston.jpg'
        if aerial.is_file() and aerial.stat().st_size<=3*1024**2:
            cat.publish(worker,task,job,aerial)
        viewer=job/'ray-paths.html'
        if viewer.is_file():
            cat.publish(worker,task,job,viewer)
        for name in names:
            cat.publish(worker,task,job,folder/name)
        rows=dict(cat.db.execute("select c.path,a.sha256 from current_artifacts c join artifacts a on c.id=a.id where c.worker=? and c.task=? and c.path like 'network-plan/%'",(worker,task)))
        html=(cat.store/'objects'/rows['network-plan/index.html']).read_bytes()[:1500].decode(errors='replace')
        for name,meta in required.items():
            key=re.search(r'<meta name="'+meta+r'" content="([0-9a-f]{64})"',html)
            if not key or rows['network-plan/'+name]!=key[1]:
                raise ValueError('The network revision is still being written')


if __name__=='__main__':
    publish()
