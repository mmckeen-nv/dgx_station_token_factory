"""Bounded dependency closure for the published AEC portfolio, never workspace files.

An active AEC task contains every historical revision. A render bundle needs only
the runtime and the revisions named by its pinned portfolio/inventory manifests.
Nothing here deletes artifacts, changes downloads, executes code, or weakens CSP.
"""
import hashlib
import json
import pathlib
import posixpath
import re
import urllib.parse
from html.parser import HTMLParser

MAX_ASSETS = 16384
MAX_TEXT_BYTES = 4 * 1024 * 1024
MAX_TOTAL_TEXT_BYTES = 16 * 1024 * 1024
OPTIONAL_REFERENCES = frozenset(('data/reference-house.json', 'data/reference-house-cad.json'))
PROJECT_KEY = re.compile(r'[a-zA-Z0-9][a-zA-Z0-9_-]{0,79}\Z')
SHA256 = re.compile(r'[a-f0-9]{64}\Z')


def applies(catalog, worker, task, entry):
    if worker != 'ubuntu-01' or entry != 'index.html':
        return False
    row = catalog.db.execute('select title from tasks where worker=? and task=?', (worker, task)).fetchone()
    return bool(row and row[0] == 'aec-current')


def local_path(base, reference):
    """Resolve a browser-relative URL without allowing another origin or root."""
    if not isinstance(reference, str) or not reference or len(reference) > 2048:
        raise ValueError('Invalid AEC dependency URL')
    if any(ord(c) < 32 or ord(c) == 127 for c in reference) or '\\' in reference:
        raise ValueError('Invalid AEC dependency URL')
    parsed = urllib.parse.urlsplit(reference)
    if parsed.scheme or parsed.netloc or parsed.path.startswith('/'):
        raise ValueError('Nonlocal AEC dependency URL')
    decoded = urllib.parse.unquote(parsed.path, errors='strict')
    # Decode exactly once: encoded schemes, separators, controls, or a second
    # decoding step must not reinterpret a checked path in the HTTP resolver.
    if not decoded or '%' in decoded or '\\' in decoded or ':' in decoded or decoded.startswith('/'):
        raise ValueError('Invalid AEC dependency URL')
    if any(ord(c) < 32 or ord(c) == 127 for c in decoded):
        raise ValueError('Invalid AEC dependency URL')
    path = posixpath.normpath(posixpath.join(posixpath.dirname(base), decoded))
    if path.startswith('/') or any(p.startswith('.') or not p for p in path.split('/')):
        raise ValueError('AEC dependency escapes publication')
    return path


def _inline(reference):
    return reference.startswith(('data:', 'blob:', '#'))


class _HTML(HTMLParser):
    def __init__(self):
        super().__init__()
        self.required, self.optional, self.code, self.styles = [], [], [], []
        self.in_script = self.in_style = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'script':
            if attrs.get('src'):
                self.required.append(attrs['src'])
            self.in_script = attrs.get('type', '') not in ('application/json', 'importmap')
        if tag == 'style':
            self.in_style = True
        if tag == 'link' and attrs.get('href'):
            self.required.append(attrs['href'])
        if tag in ('img', 'source', 'video', 'audio') and attrs.get('src'):
            self.required.append(attrs['src'])
        if attrs.get('style'):
            self.styles.append(attrs['style'])
        if tag == 'a' and attrs.get('href'):
            self.optional.append(attrs['href'])

    def handle_endtag(self, tag):
        if tag == 'script':
            self.in_script = False
        if tag == 'style':
            self.in_style = False

    def handle_data(self, text):
        if self.in_script:
            self.code.append(text)
        if self.in_style:
            self.styles.append(text)


def _js_refs(text):
    # Only literal runtime URLs; template model fetches are resolved from the
    # portfolio schema below. Do not execute or attempt to evaluate worker code.
    patterns = (
        r'''\bfrom\s*['"]([^'"\r\n]+)['"]''',
        r'''\bimport\s*['"]([^'"\r\n]+)['"]''',
        r'''\b(?:import|fetch|loadJSON)\s*\(\s*['"]([^'"\r\n]+)['"]\s*(?=[,)])''',
        r'''\bnew\s+URL\s*\(\s*['"]([^'"\r\n]+)['"]\s*,\s*import\.meta\.url''',
    )
    return [ref for pattern in patterns for ref in re.findall(pattern, text)]


def _css_refs(text):
    return [r.strip().strip('\"\'') for r in re.findall(r'url\(\s*([^)]*?)\s*\)', text)] + re.findall(r'''@import\s*['"]([^'"]+)['"]''', text)


class _Closure:
    def __init__(self, catalog, worker, task, types, entry_id):
        self.catalog, self.worker, self.task, self.types = catalog, worker, task, types
        self.entry_id = entry_id
        self.manifest, self.pending = {}, []
        self.optional = set(OPTIONAL_REFERENCES)
        self.total_text = 0

    def add(self, path, project_base=None, expected_sha=None):
        # Revalidate every discovered URL, including manifest-provided paths.
        if local_path('index.html', path) != path:
            raise ValueError('Noncanonical AEC dependency path')
        if pathlib.PurePosixPath(path).suffix.lower() not in self.types:
            raise ValueError('Unsupported AEC render dependency')
        if path in self.manifest:
            if expected_sha:
                self.check_sha(self.manifest[path], expected_sha)
            return
        if len(self.manifest) >= MAX_ASSETS:
            raise ValueError('AEC render dependency limit exceeded')
        row = self.catalog.db.execute('select id from current_artifacts where worker=? and task=? and path=?', (self.worker, self.task, path)).fetchone()
        identity = self.entry_id if path == 'index.html' else row[0] if row else None
        if not identity:
            raise FileNotFoundError('Missing AEC dependency: ' + path)
        file, name, size, _ = self.catalog.asset(identity)
        if name != path or not file.is_file() or file.stat().st_size != size:
            raise FileNotFoundError('Incomplete AEC dependency: ' + path)
        if expected_sha:
            self.check_sha(identity, expected_sha)
        self.manifest[path] = identity
        self.pending.append((path, file, size, project_base))

    def check_sha(self, identity, expected):
        if not isinstance(expected, str) or not SHA256.fullmatch(expected):
            raise ValueError('Invalid AEC mesh hash')
        file, _, _, _ = self.catalog.asset(identity)
        if file.name != expected:
            raise ValueError('AEC inventory does not match published mesh')

    def ref(self, base, reference, project_base=None, optional=False, expected_sha=None):
        if isinstance(reference, str) and _inline(reference):
            return
        path = local_path(base, reference)
        if optional or path in OPTIONAL_REFERENCES:
            if len(self.optional) >= MAX_ASSETS and path not in self.optional:
                raise ValueError('AEC optional dependency limit exceeded')
            self.optional.add(path)
        else:
            self.add(path, project_base, expected_sha)

    def read(self, file, size):
        if size > MAX_TEXT_BYTES or self.total_text + size > MAX_TOTAL_TEXT_BYTES:
            raise ValueError('AEC dependency text limit exceeded')
        with file.open('rb') as stream:
            raw = stream.read(MAX_TEXT_BYTES + 1)
        if len(raw) != size or hashlib.sha256(raw).hexdigest() != file.name:
            raise ValueError('AEC dependency object integrity failure')
        self.total_text += size
        return raw.decode('utf-8')

    def project(self, data):
        if not isinstance(data, dict):
            raise ValueError('Invalid AEC project')
        key = data.get('key', data.get('project'))
        if not isinstance(key, str) or not PROJECT_KEY.fullmatch(key):
            raise ValueError('Invalid AEC project key')
        base = 'models/' + key + '/'
        inventory = data.get('inventory')
        if not isinstance(inventory, list):
            raise ValueError('AEC project is missing its inventory')
        self.inventory(inventory, base)
        self.ref('index.html', data.get('inventory_url') or base + 'inventory.json', base)

    def inventory(self, data, base):
        if not isinstance(data, list):
            raise ValueError('Invalid AEC inventory')
        for item in data:
            if not isinstance(item, dict) or not isinstance(item.get('file'), str):
                raise ValueError('Invalid AEC inventory object')
            self.ref(base + '_manifest.json', item['file'], base, expected_sha=item.get('mesh_sha256'))

    def paths(self, data, path, project_base):
        # Explicit path manifests may nest files/paths. Provenance/source fields
        # are intentionally not URLs: native CAD sources are original downloads.
        if isinstance(data, str):
            self.ref(path, data, project_base)
        elif isinstance(data, list):
            for value in data:
                self.paths(value, path, project_base)
        elif isinstance(data, dict):
            explicit = {'file', 'url', 'uri', 'path', 'paths', 'files'}
            mapping = not (data.keys() & explicit)
            for key, value in data.items():
                if key in explicit or mapping:
                    self.paths(value, path, project_base)
        else:
            raise ValueError('Invalid AEC path manifest')

    def json_refs(self, data, path, project_base):
        if path == 'data/portfolio.json' and (not isinstance(data, dict) or 'projects' not in data):
            raise ValueError('Invalid AEC portfolio')
        if path in OPTIONAL_REFERENCES and (not isinstance(data, dict) or 'inventory' not in data):
            raise ValueError('Invalid AEC reference project')
        if isinstance(data, dict) and 'projects' in data:
            if not isinstance(data['projects'], list) or not data['projects']:
                raise ValueError('Invalid AEC portfolio')
            for project in data['projects']:
                self.project(project)
        elif isinstance(data, dict) and 'inventory' in data:
            self.project(data)
        elif isinstance(data, list) and project_base:
            self.inventory(data, project_base)
        elif isinstance(data, dict):
            for key in ('paths', 'files'):
                if key in data:
                    self.paths(data[key], path, project_base)
            # glTF external buffers and textures are local immutable assets too.
            for key in ('buffers', 'images'):
                items = data.get(key, [])
                if not isinstance(items, list):
                    raise ValueError('Invalid AEC glTF dependency list')
                for item in items:
                    if not isinstance(item, dict):
                        raise ValueError('Invalid AEC glTF dependency')
                    if 'uri' in item:
                        self.ref(path, item['uri'], project_base)

    def drain(self):
        while self.pending:
            path, file, size, project_base = self.pending.pop()
            suffix = pathlib.PurePosixPath(path).suffix.lower()
            if suffix not in ('.html', '.js', '.mjs', '.css', '.json', '.gltf'):
                continue
            text = self.read(file, size)
            if suffix in ('.json', '.gltf'):
                self.json_refs(json.loads(text), path, project_base)
                continue
            refs = []
            if suffix == '.html':
                parser = _HTML()
                parser.feed(text)
                refs += parser.required + _js_refs('\n'.join(parser.code)) + _css_refs('\n'.join(parser.styles))
                for ref in parser.optional:
                    if not _inline(ref):
                        # Supporting studies may have disappeared from the
                        # current publication. They do not gate the CAD viewer.
                        try:
                            self.ref(path, ref, optional=True)
                        except ValueError:
                            pass
            elif suffix in ('.js', '.mjs'):
                refs += _js_refs(text)
            else:
                refs += _css_refs(text)
            for ref in refs:
                self.ref(path, ref)

    def finish(self):
        self.add('index.html')
        self.add('data/portfolio.json')
        self.drain()
        # Optional references are atomic subtrees: do not expose their JSON if
        # its model files are missing. The viewer can then use current CAD.
        attempted = set()
        while self.optional - attempted:
            path = min(self.optional - attempted)
            attempted.add(path)
            before = self.manifest.copy()
            try:
                self.add(path)
                self.drain()
            except (ValueError, FileNotFoundError, UnicodeError):
                self.manifest = before
                self.pending.clear()
        return self.manifest


def create_manifest(catalog, worker, task, entry_id, types):
    # Cross-process publishers use another SQLite connection. All lookups must
    # see one snapshot; no writer lock is acquired and no current rows change.
    catalog.db.execute('SAVEPOINT aec_render_snapshot')
    try:
        return _Closure(catalog, worker, task, types, entry_id).finish()
    finally:
        catalog.db.execute('RELEASE aec_render_snapshot')


def table(catalog):
    catalog.db.execute('CREATE TABLE IF NOT EXISTS aec_render_heads(worker TEXT,task TEXT,entry TEXT,bundle TEXT,PRIMARY KEY(worker,task,entry))')


def head(catalog, worker, task, entry):
    row = catalog.db.execute('select bundle from aec_render_heads where worker=? and task=? and entry=?', (worker, task, entry)).fetchone()
    return row[0] if row else None


def remember(catalog, worker, task, entry, bundle):
    # Called in the same transaction that inserts the immutable, complete bundle.
    catalog.db.execute('insert into aec_render_heads values(?,?,?,?) on conflict(worker,task,entry) do update set bundle=excluded.bundle', (worker, task, entry, bundle))


def previous(catalog, worker, task, entry, types):
    """Return only a still-valid, previously verified closure; never a broad one.

    Retention remains authoritative. A stale head does not resurrect removed
    artifacts or prevent their expiry, and its unchanged URL pins its old data.
    """
    bundle = head(catalog, worker, task, entry)
    if not bundle or not SHA256.fullmatch(bundle):
        return None
    row = catalog.db.execute('select manifest from render_bundles where id=? and worker=? and task=? and length(manifest)<=4194304', (bundle, worker, task)).fetchone()
    if not row:
        return None
    raw = row[0]
    if hashlib.sha256((worker + '\0' + task + '\0' + raw).encode()).hexdigest() != bundle:
        return None
    try:
        manifest = json.loads(raw)
        if not isinstance(manifest, dict) or entry not in manifest or len(manifest) > MAX_ASSETS:
            return None
        for path, identity in manifest.items():
            if local_path('index.html', path) != path or pathlib.PurePosixPath(path).suffix.lower() not in types:
                return None
            file, name, size, _ = catalog.asset(identity)
            if name != path or not file.is_file() or file.stat().st_size != size:
                return None
    except (ValueError, FileNotFoundError, TypeError):
        return None
    return bundle
