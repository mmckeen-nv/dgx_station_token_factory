"""Keep the Spaceflight preview coherent across partial exports and catalog resets."""
import gzip
import json
import posixpath
import re
from html.parser import HTMLParser
from urllib.parse import unquote, urlsplit

WORKER = 'ubuntu-02'
GROUP = 'spaceflight-current'
PREFIX = GROUP + '/'
ENTRY = 'space.html'
MODULE = re.compile(r"""(?:^|[;\n])\s*(?:import\s*(?:[^;'"]*?\sfrom\s*)?|export\s+[^;'"]*?\sfrom\s*)['"]([^'"]+)['"]|\bimport\s*\(\s*['"]([^'"]+)['"]""", re.M)

def catalog_files(catalog, task):
    return {p: (size, mtime, catalog.store / 'objects' / sha)
            for p, size, mtime, sha in catalog.db.execute(
                'select c.path,a.size,a.mtime_ns,a.sha256 from current_artifacts c '
                'join artifacts a on a.id=c.id where c.worker=? and c.task=?', (WORKER, task))}

def reconcile(catalog, mapping, seen):
    """Only skip uploads whose matching bytes still exist in the catalog."""
    files = catalog_files(catalog, mapping.get(GROUP))
    def present(key, fp):
        record = files.get(key[len(PREFIX):])
        return record and list(record[:2]) == fp and record[2].is_file() and record[2].stat().st_size == fp[0]
    return {key: fp for key, fp in seen.items() if not key.startswith(PREFIX) or present(key, fp)}

class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.refs = []
    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == 'script' and a.get('src'):
            self.refs.append(a['src'])
        if tag == 'link' and a.get('rel') == 'stylesheet' and a.get('href'):
            self.refs.append(a['href'])

def validate(files):
    """Check the entry, recursive ES imports and fleet asset references."""
    visited = set()
    def require(owner, ref, module=False):
        url = urlsplit(ref)
        if url.scheme or url.netloc or ref.startswith('/') or (module and not ref.startswith(('./','../'))):
            raise ValueError('Non-local Spaceflight dependency: ' + ref)
        path = posixpath.normpath(posixpath.join(posixpath.dirname(owner), unquote(url.path)))
        file = files.get(path)
        if file is None or not file.is_file() or not file.stat().st_size:
            raise ValueError('Missing Spaceflight dependency: ' + path)
        return path, file
    def script(owner, ref, module=False):
        path, file = require(owner, ref, module)
        if path in visited or not path.endswith(('.js','.mjs')):
            return
        visited.add(path)
        for match in MODULE.finditer(file.read_text()):
            script(path, match[1] or match[2], True)
    page = Page()
    page.feed(require('', ENTRY)[1].read_text())
    for ref in page.refs:
        script(ENTRY, ref)
    script(ENTRY, './fleet.js')
    for path in ('publication.json','star-field.json','fleet-data.json'):
        require(ENTRY, path)
    index = files.get('fleet-index.bin')
    if index:
        with gzip.open(index, 'rt') as stream:
            fleet = json.load(stream)
    else:
        with files['fleet-data.json'].open() as stream:
            fleet = json.load(stream)
    if not fleet.get('objects') or not fleet.get('missions'):
        raise ValueError('Empty Spaceflight fleet data')
    for record in fleet['objects'] + fleet['known'] + fleet['missions']:
        for key in ('model_url','result_url','ephemeris_file'):
            if record.get(key):
                require(ENTRY, record[key])
        if record.get('radius_km') and record['id'] != 'pluto':
            require(ENTRY, 'assets/'+record['id']+'.jpg')
