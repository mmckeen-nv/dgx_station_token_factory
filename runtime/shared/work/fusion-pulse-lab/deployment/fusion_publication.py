"""Ubuntu-05 desktop and gallery share the last completed TORAX pair."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path.home() / 'workloads'
PACKAGE = ROOT / 'fusion-pulse-lab' / 'presentation'
LATEST = ROOT / 'deliverables' / 'fusion-pulse' / 'latest.json'
OUT = ROOT / 'evidence' / 'fusion-current'
MARKER = ROOT / 'fusion-pulse-lab' / 'publication.json'


def store(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temp = Path(stream.name)
        try:
            stream.write(data)
            stream.flush()
            os.fchmod(stream.fileno(), 0o644)
        except BaseException:
            temp.unlink(missing_ok=True)
            raise
    try:
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def refresh():
    page = OUT / 'index.html'
    if not LATEST.exists():
        return MARKER.exists() and page.is_file()
    if LATEST.is_symlink() or LATEST.stat().st_size > 8 * 1024**2:
        raise ValueError('Unsafe or oversized TORAX pair')
    pair = LATEST.read_bytes()
    source = hashlib.sha256(pair).hexdigest()
    version = hashlib.sha256()
    for name in ('render_live.py','orbits.py','comparison.html','vessel.webp'):
        version.update(name.encode())
        version.update((PACKAGE/name).read_bytes())
    revision = version.hexdigest()
    try:
        last = json.loads(MARKER.read_text())
    except (OSError, ValueError):
        last = {}
    if last.get('pair_sha256') == source and last.get('renderer_sha256') == revision and page.is_file():
        return True
    OUT.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory() as directory:
        staging = Path(directory)
        (staging / 'pair.json').write_bytes(pair)
        subprocess.run([sys.executable, str(PACKAGE / 'render_live.py'), str(staging / 'pair.json'),
                        '--out', str(staging / 'index.html')], check=True, timeout=45, capture_output=True)
        result = (staging / 'index.html').read_bytes()
        if not 1000 < len(result) < 8*1024**2:
            raise ValueError('Out-of-range presentation size')
        store(OUT / 'matched-pair.json', pair)
        meta = {'entrypoint':'index.html','title':'Fusion Pulse Lab',
                'summary':'Latest completed matched CPU TORAX shots from Ubuntu-05 Hermes.',
                'artifacts':[{'path':'index.html'},{'path':'matched-pair.json'}]}
        store(OUT / 'artifact-manifest.json', json.dumps(meta).encode())
        store(page, result)
        store(MARKER, json.dumps({'pair_sha256':source,'renderer_sha256':revision,
                                  'page_sha256':hashlib.sha256(result).hexdigest()}).encode())
    return True


def desktop():
    """Provide the native viewer its canonical output and a cheap revision token."""
    try:
        publication = json.loads(MARKER.read_text())
        page = OUT / 'index.html'
        saved = page.stat().st_mtime
    except (OSError, ValueError):
        return None
    rel = page.relative_to(ROOT).as_posix()
    snapshot = {'name':'Fusion Pulse Lab','current_cycle':'fusion-current',
            'human_control':(ROOT/'HUMAN_CONTROL').exists(),
            'held':any((ROOT/n).exists() for n in ('STOP','DRAIN')),
            'file_count':2,'spaceflight':False,'url':'/published/'+rel,
            'path':rel,'cycle':'fusion-current','saved_at':saved,'revision':publication['page_sha256']}

    state_file = ROOT / 'desktop-output-state.json'
    encoded = json.dumps(snapshot).encode()
    if not state_file.is_file() or state_file.read_bytes() != encoded:
        store(state_file, encoded)
    return snapshot
