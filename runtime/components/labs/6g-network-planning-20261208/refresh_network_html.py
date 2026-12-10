"""Apply viewer changes to the current verified search without running a new search."""
import argparse
import fcntl
import hashlib
import re
import os
import tempfile
from pathlib import Path
from ray_navigation import has_comparison, navigation



def refresh(folder, tool):
    with (folder / '.advance.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        entry = folder / 'index.html'
        previous = entry.read_text()
        page = (tool / 'network.html').read_text()
        for path, meta, marker in [('links.json', 'radio-links', '__LINKS_SHA__'),
                                    ('plan.json', 'radio-plan', '__PLAN_SHA__'),
                                    ('preview.png', 'swarm-output-preview', '__POSTER_SHA__')]:
            digest = hashlib.sha256((folder / path).read_bytes()).hexdigest()
            if f'<meta name="{meta}" content="{digest}">' not in previous:
                raise ValueError(f'{path} changed since this viewer was published')
            page = page.replace(marker, digest)
        for ident, marker in [('result','__PLAN__'), ('geometry','__SCENE_GEOMETRY__'),
                              ('receiver-evidence','__RECEIVER_DATA__')]:
            record = re.search(rf'<script id="{ident}" type="application/json">(.+?)</script>',previous,re.S)
            if record is None:
                raise ValueError(f'Missing embedded {ident}')
            page = page.replace(marker, record[1])
        comparison = has_comparison(folder.parent) and (folder.parent/'ray-paths.html').is_file()
        page = page.replace('__RAY_NAVIGATION__',navigation(comparison))
        page = page.replace('__RECEIVER_CONTROLS__',(tool/'receiver_replay.js').read_text())
        page = page.replace('__SCENE_LIBRARY__',(tool/'network_scene.bundle.js').read_text())
        if page != previous:
            with tempfile.NamedTemporaryFile(dir=folder,delete=False) as output:
                output.write(page.encode())
                os.fchmod(output.fileno(),entry.stat().st_mode & 0o777)
            os.replace(output.name,entry)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder',type=Path)
    args=parser.parse_args()
    refresh(args.folder,Path(__file__).resolve().parent)
