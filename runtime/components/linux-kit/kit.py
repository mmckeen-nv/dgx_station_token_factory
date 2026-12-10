#!/usr/bin/env python3
"""Prepare a pinned dependency cache and build the demo; never activate services."""
import argparse
import concurrent.futures
import copy
import datetime
import fcntl
import hashlib
import http.client
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

SCHEMA = 1
CHUNK = 4 * 1024 * 1024


def digest(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        while data := f.read(CHUNK):
            h.update(data)
    return h.hexdigest()


def safe_name(name):
    p = PurePosixPath(name)
    if not name or p.is_absolute() or '..' in p.parts or '\\' in name or str(p) != name:
        raise ValueError('Unsafe payload name')
    return name


def safe_path(root, name):
    p = root / safe_name(name)
    for ancestor in [p, *p.parents]:
        if ancestor == root.parent:
            break
        if ancestor.is_symlink():
            raise ValueError('Linked cache paths are not allowed: ' + name)
    return p


def checked(path, record):
    return (path.is_file() and not path.is_symlink()
            and path.stat().st_size == record['bytes']
            and digest(path) == record['sha256'])


def atomic_json(path, data):
    tmp = path.with_name(path.name + '.new')
    if tmp.is_symlink():
        raise ValueError('Refusing linked metadata')
    tmp.write_text(json.dumps(data, indent=2) + '\n')
    tmp.replace(path)


def load_kit(kit):
    package = json.loads((kit / 'PACKAGE.json').read_text())
    if package.get('schema') != SCHEMA or package.get('variant') not in {'full', 'essentials'}:
        raise ValueError('Unsupported package')
    for name, record in package['files'].items():
        safe_name(name)
        # Dependency payloads are checked when selected; the launcher and lock
        # are checked before they can control any downloads or subprocesses.
        if not name.startswith('payload/') and not checked(safe_path(kit, name), record):
            raise ValueError('Package metadata/code checksum mismatch: ' + name)
    manifest_path = kit / 'release-manifest.json'
    if digest(manifest_path) != package['release_manifest_sha256']:
        raise ValueError('Release lock mismatch')
    manifest = json.loads(manifest_path.read_text())
    if manifest.get('schema') != 1 or manifest.get('models_included') is not False or manifest.get('missing'):
        raise ValueError('Release must be complete and exclude model weights')
    for name, record in manifest['files'].items():
        safe_name(name)
        if not isinstance(record['bytes'], int) or record['bytes'] < 0:
            raise ValueError('Invalid payload size')
        if len(record['sha256']) != 64 or any(c not in '0123456789abcdef' for c in record['sha256']):
            raise ValueError('Invalid payload checksum')
        included = package['files'].get('payload/' + name)
        if included is not None and included != record:
            raise ValueError('Package payload differs from the release lock: ' + name)
        if package['variant'] == 'full' and included is None:
            raise ValueError('Full kit omits a required payload: ' + name)
    return package, manifest


def select_manifest(manifest, role):
    roles = ['core', 'peer'] if role == 'all' else [role]
    keys = set().union(*(set(manifest['required_dependencies'][r]) for r in roles))
    selected = {name for name in manifest['files']
                if not name.startswith(('assets/', 'apt/', 'platform-apt/'))}
    for key in keys:
        dep = manifest['dependencies'][key]
        selected.add(dep['file'])
        if dep['kind'] in {'apt', 'platform-apt'}:
            prefix = dep['file'].split('/')[0] + '/'
            selected.update(n for n in manifest['files'] if n.startswith(prefix))
    result = copy.deepcopy(manifest)
    result['dependencies'] = {k: v for k, v in manifest['dependencies'].items() if k in keys}
    result['files'] = {n: v for n, v in manifest['files'].items() if n in selected}
    # Keep both role requirements: the underlying installer must reject an
    # attempt to use a peer-only cache as a core installation, or vice versa.
    return result


class SafeRedirect(urllib.request.HTTPRedirectHandler):
    def __init__(self, allow_http=False):
        self.allow_http = allow_http

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        validate_url(newurl, self.allow_http)
        if req.full_url.startswith('https:') and not newurl.startswith('https:'):
            raise ValueError('HTTPS downgrade refused')
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def validate_url(url, allow_http=False):
    p = urllib.parse.urlsplit(url)
    if p.scheme not in ({'https', 'http'} if allow_http else {'https'}) or not p.hostname:
        raise ValueError('Use an HTTPS artifact source (HTTP requires --allow-http)')
    if p.username or p.password or p.query or p.fragment:
        raise ValueError('Credentials, queries and fragments are not allowed in artifact URLs')
    return url


def download(url, target, record, allow_http=False):
    validate_url(url, allow_http)
    opener = urllib.request.build_opener(SafeRedirect(allow_http))
    part = target.with_name(target.name + '.part')
    if part.is_symlink() or (part.exists() and not part.is_file()):
        raise ValueError('Unsafe partial download')
    for attempt in range(3):
        offset = part.stat().st_size if part.exists() else 0
        if offset > record['bytes']:
            raise ValueError('Oversized partial download: ' + target.name)
        if offset == record['bytes']:
            break
        headers = {'Accept-Encoding': 'identity', 'User-Agent': 'DGX-Demo-Build-Kit/1'}
        if offset:
            headers['Range'] = 'bytes=' + str(offset) + '-'
        try:
            with opener.open(urllib.request.Request(url, headers=headers), timeout=60) as response:
                validate_url(response.url, allow_http)
                if response.status == 206:
                    expected = f'bytes {offset}-{record["bytes"] - 1}/{record["bytes"]}'
                    if response.headers.get('Content-Range') != expected:
                        raise ValueError('Server returned an unexpected byte range')
                    mode = 'ab'
                elif response.status == 200:
                    # A server without Range support must restart, never append.
                    offset = 0
                    mode = 'wb'
                else:
                    raise ValueError('Unexpected HTTP response')
                length = response.headers.get('Content-Length')
                if length is not None and int(length) != record['bytes'] - offset:
                    raise ValueError('Unexpected Content-Length')
                with part.open(mode) as stream:
                    written = offset
                    while chunk := response.read(CHUNK):
                        written += len(chunk)
                        if written > record['bytes']:
                            raise ValueError('Downloaded data exceeds the pinned size')
                        stream.write(chunk)
            if part.stat().st_size == record['bytes']:
                break
        except urllib.error.HTTPError as exc:
            if exc.code not in {408, 429, 500, 502, 503, 504}:
                raise RuntimeError(f'Artifact HTTP {exc.code}: {target.name}') from None
            if attempt == 2:
                raise RuntimeError('Artifact server failed: ' + target.name) from None
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError, http.client.HTTPException):
            if attempt == 2:
                raise RuntimeError('Download interrupted; partial file retained: ' + target.name) from None
        time.sleep(attempt + 1)
    if not checked(part, record):
        raise ValueError('Download checksum mismatch; partial retained: ' + target.name)
    part.replace(target)


def copy_payload(source, target, record):
    if not source.is_file() or source.is_symlink():
        raise ValueError('Missing local payload: ' + source.name)
    # Copies keep a mutable cache from modifying a verified release via hard links.
    part = target.with_name(target.name + '.part')
    if part.exists():
        if part.is_symlink() or not part.is_file():
            raise ValueError('Unsafe local partial file')
    with source.open('rb') as src, part.open('wb') as dst:
        h = hashlib.sha256()
        size = 0
        while chunk := src.read(CHUNK):
            size += len(chunk)
            if size > record['bytes']:
                raise ValueError('Local payload exceeds pinned size')
            dst.write(chunk)
            h.update(chunk)
    if size != record['bytes'] or h.hexdigest() != record['sha256']:
        raise ValueError('Local payload checksum mismatch: ' + source.name)
    part.replace(target)


def cache_lock(cache, identity):
    if cache.is_symlink():
        raise ValueError('Cache must not be a symlink')
    cache.mkdir(parents=True, exist_ok=True)
    lock = cache / '.prepare.lock'
    if lock.is_symlink():
        raise ValueError('Unsafe lock')
    stream = lock.open('a+')
    try:
        fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        marker = cache / '.build-kit-owner.json'
        if marker.exists():
            if marker.is_symlink() or json.loads(marker.read_text()) != identity:
                raise ValueError('Cache belongs to another release or role')
        else:
            if any(p.name != '.prepare.lock' for p in cache.iterdir()):
                raise ValueError('Refusing a nonempty, unowned cache')
            atomic_json(marker, identity)
    except BaseException:
        stream.close()
        raise
    return stream


def prepare(kit, cache, role, source=None, source_dir=None, jobs=3, allow_http=False):
    package, original = load_kit(kit)
    manifest = select_manifest(original, role)
    if source:
        validate_url(source, allow_http)
    if package['variant'] == 'full' and (source or source_dir):
        raise ValueError('Full kit uses only its included cache; no download source is accepted')
    missing = [n for n in manifest['files'] if not (kit / 'payload' / n).is_file() and not (cache / n).is_file()]
    if missing and not (source or source_dir):
        raise ValueError('Essentials needs --source HTTPS_URL or --source-dir pointing to a full kit payload directory')
    if cache == kit or cache.is_relative_to(kit):
        raise ValueError('Put the working cache outside the distribution directory')
    identity = {'schema': SCHEMA, 'release_manifest_sha256': package['release_manifest_sha256'], 'role': role}
    with cache_lock(cache, identity):
        atomic_json(cache / 'preparation.json', {**identity, 'status': 'PREPARING'})

        def one(item):
            name, record = item
            target = safe_path(cache, name)
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.exists():
                if not checked(target, record):
                    raise ValueError('Existing cache payload is corrupt; inspect before replacing: ' + name)
                return
            local = safe_path(kit / 'payload', name)
            if local.is_file():
                copy_payload(local, target, record)
            elif source_dir:
                copy_payload(safe_path(source_dir, name), target, record)
            else:
                url = source.rstrip('/') + '/' + urllib.parse.quote(name, safe='/')
                download(url, target, record, allow_http)
            print('READY ' + name, flush=True)

        with concurrent.futures.ThreadPoolExecutor(max_workers=jobs) as pool:
            list(pool.map(one, manifest['files'].items()))
        atomic_json(cache / 'manifest.json', manifest)
        sums = ''.join(f'{r["sha256"]}  {n}\n' for n, r in sorted(manifest['files'].items()))
        (cache / 'SHA256SUMS').write_text(sums)
        receipt = {**identity, 'status': 'PREPARED', 'verified_files': len(manifest['files']),
                   'payload_bytes': sum(r['bytes'] for r in manifest['files'].values()),
                   'manifest_sha256': digest(cache / 'manifest.json'),
                   'prepared_at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
                   'network_source_used': bool(source), 'models_included': False, 'services_started': False}
        atomic_json(cache / 'preparation.json', receipt)
    print(json.dumps(receipt, indent=2))
    return receipt


def verify_kit(kit):
    package, manifest = load_kit(kit)
    for name, record in package['files'].items():
        if not checked(safe_path(kit, name), record):
            raise ValueError('Package checksum mismatch: ' + name)
    print(json.dumps({'variant': package['variant'], 'verified_files': len(package['files']),
                      'status': 'PACKAGE_VERIFIED', 'fresh_hardware_qualified': False}))


def build(kit, cache, config):
    package, original = load_kit(kit)
    receipt = json.loads((cache / 'preparation.json').read_text())
    if receipt.get('status') != 'PREPARED' or receipt.get('release_manifest_sha256') != package['release_manifest_sha256']:
        raise ValueError('Prepare this release first')
    site = json.loads(config.read_text())
    role = site['role']
    if receipt['role'] not in {'all', role}:
        raise ValueError('This cache is prepared for a different station role')
    expected = select_manifest(original, receipt['role'])
    if json.loads((cache / 'manifest.json').read_text()) != expected:
        raise ValueError('Prepared manifest differs from the release lock')
    # Verification precedes executing scripts from a downloaded working cache.
    for name, record in expected['files'].items():
        if not checked(safe_path(cache, name), record):
            raise ValueError('Prepared cache checksum mismatch: ' + name)
    root = Path(site['root'])
    if root.exists() or root.is_symlink():
        saved = root / 'installation.json'
        if (root.is_symlink() or not (root / '.installer-owner.json').is_file()
                or not saved.is_file() or json.loads(saved.read_text()).get('phase') != 'INSTALLED_STOPPED'
                or json.loads(saved.read_text()).get('manifest_sha256') != digest(cache / 'manifest.json')
                or json.loads((root / 'site.json').read_text()) != site):
            raise ValueError('Existing installation does not match; nothing overwritten')
        raise ValueError('Already installed. To retry only a failed application build, use services.py bootstrap as documented')
    subprocess.run([sys.executable, str(cache / 'installer.py'), 'install', '--bundle', str(cache), '--config', str(config)], check=True)
    subprocess.run([sys.executable, str(cache / 'services.py'), '--config', str(root / 'site.json'), 'bootstrap'], check=True)
    print(json.dumps({'status': 'BUILT_STOPPED', 'role': role, 'root': str(root), 'services_started': False,
                      'models_downloaded': False, 'fresh_hardware_qualified': False}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--kit', type=Path, default=Path(__file__).resolve().parent)
    sub = parser.add_subparsers(dest='action', required=True)
    sub.add_parser('verify')
    plan = sub.add_parser('plan')
    plan.add_argument('--role', choices=['core', 'peer', 'all'], required=True)
    prep = sub.add_parser('prepare')
    prep.add_argument('--role', choices=['core', 'peer', 'all'], required=True)
    prep.add_argument('--cache', type=Path, required=True)
    source = prep.add_mutually_exclusive_group()
    source.add_argument('--source', help='HTTPS artifact root containing assets/, apt/, and platform-apt/')
    source.add_argument('--source-dir', type=Path)
    prep.add_argument('--allow-http', action='store_true', help='Explicitly permit a trusted HTTP mirror; checksums still required')
    prep.add_argument('--jobs', type=int, choices=range(1, 9), default=3)
    make = sub.add_parser('build')
    make.add_argument('--cache', type=Path, required=True)
    make.add_argument('--config', type=Path, required=True)
    args = parser.parse_args()
    kit = args.kit.absolute()
    if args.action == 'verify':
        verify_kit(kit)
    elif args.action == 'plan':
        package, original = load_kit(kit)
        m = select_manifest(original, args.role)
        included = sum(r['bytes'] for n, r in m['files'].items() if (kit / 'payload' / n).is_file())
        total = sum(r['bytes'] for r in m['files'].values())
        print(json.dumps({'variant': package['variant'], 'role': args.role, 'cache_bytes': total,
                          'included_bytes': included, 'download_bytes': total - included,
                          'downloads_models': False, 'starts_services': False}, indent=2))
    elif args.action == 'prepare':
        prepare(kit, args.cache.absolute(), args.role, args.source,
                args.source_dir.absolute() if args.source_dir else None, args.jobs, args.allow_http)
    else:
        build(kit, args.cache.absolute(), args.config.absolute())


if __name__ == '__main__':
    try:
        main()
    except (ValueError, RuntimeError, OSError, subprocess.CalledProcessError) as exc:
        print('Build kit stopped: ' + str(exc), file=sys.stderr)
        sys.exit(1)
