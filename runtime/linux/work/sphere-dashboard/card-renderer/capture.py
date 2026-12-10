"""Refresh orbit posters from this swarm's published outputs, one browser tab at a time."""
import argparse
import base64
from contextlib import suppress
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time
from urllib.parse import urlsplit
from urllib.request import urlopen

from playwright.sync_api import Error, sync_playwright

ORIGIN = 'http://__DGX_LOOPBACK__:3110'
ASSET = re.compile(r'/(?:api/preview|viewer)/[a-f0-9]{64}')
WORKER = re.compile(r'[a-z][a-z0-9-]*-\d{2}')


def load(path):
    try:
        return json.loads(path.read_bytes())
    except (OSError, ValueError):
        return {}


def save(path, content):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        temp.write(content)
        os.fchmod(temp.fileno(), 0o644)
    os.replace(temp.name, path)


def capture_target(row, station):
    ident = row['id']
    if not WORKER.fullmatch(ident) or (station and ident in ('ubuntu-01', 'cfd-01')):
        return None  # Station has native live guest images.
    preview = row.get('preview') or {}
    direct = row.get('direct_output') or {}
    draft = row.get('current_draft') or {}
    revision = preview.get('revision') or row.get('revision')
    if not station and ident == 'ubuntu-04':
        return '/vm-visualizer/04/', revision
    if ident in ('windows-01', 'ubuntu-05'):
        return '/result-preview.html?agent=' + ident + '&interactive=1', revision
    if ident == 'hermes-10' and not row.get('result_reader') and preview.get('path') == 'index.html':
        return '/analysis/retrieval/', revision
    for source in (direct, preview, draft):
        url = source.get('url') or ''
        if ASSET.fullmatch(url):
            return url, revision
    return None


def jobs(store, rows, station):
    pending = []
    for row in rows:
        target = capture_target(row, station)
        if not target:
            continue
        url, revision = target
        old = load(store / (row['id'] + '.json'))
        fresh = (old.get('format') == 3 and old.get('source') == url and
                 old.get('revision') == revision and old.get('current_task') == row['current_task'] and
                 re.fullmatch(r'[a-f0-9]{64}', old.get('digest', '')) and
                 (store / row['id'] / (old['digest'] + '.jpg')).is_file())
        if fresh and old.get('artifact_path') and (not old.get('checked_figure') or time.time() - old['at'] >= 900):
            fresh = False
        if fresh and (row['id'] not in ('windows-01', 'ubuntu-05', 'ubuntu-04') or time.time() - old['at'] < 300):
            continue
        preview = row.get('preview') or {}
        image_file = preview.get('url') == url and preview.get('kind') == 'image'
        pending.append((old.get('at', 0), row['id'], url, revision, row['current_task'], image_file))
    return sorted(pending)


def allow_dashboard_reads(route):
    request = route.request
    url = urlsplit(request.url)
    if request.method in ('GET', 'HEAD') and url.scheme == 'http' and url.netloc == '__DGX_LOOPBACK__:3110':
        route.continue_()
    else:
        route.abort()


READY = """() => {
 const warning = document.querySelector('#publication-runtime-error')?.innerText || '';
 const text = (document.body?.innerText || '').replace(warning, '').trim();
 const visual = [...document.querySelectorAll('canvas,svg,img,video,table')].some(node => {
   const box = node.getBoundingClientRect();
   return box.width > 80 && box.height > 35 &&
     (!(node instanceof HTMLImageElement) || node.naturalWidth > 0);
 });
 const controls = document.querySelectorAll('input,select,button').length;
 return (visual || text.length > 80 || (text.length > 15 && controls >= 2)) && !/^(502 Bad Gateway|404 Not Found|Service Unavailable)$/i.test(document.title);
}"""


def capture(browser, url, image_file=False):
    if url == '/vm-visualizer/04/' and not os.environ.get('MICRODUCK_POSTER_DISPLAY'):
        # The standard headless Firefox backend lacks WebGL. Give this one
        # native scene a private X display and keep the browser sandbox active.
        import sys
        directory = Path(__file__).resolve().parent
        binaries = directory / 'display/usr/bin'
        environment = dict(os.environ, MICRODUCK_POSTER_DISPLAY='1', LIBGL_ALWAYS_SOFTWARE='1',
                           PATH=str(binaries) + ':' + os.environ['PATH'])
        return subprocess.check_output(
            [str(binaries / 'xvfb-run'), '-a', '--server-args=-screen 0 1024x768x24 -nolisten tcp',
             sys.executable, str(directory / 'capture_linux_scene.py')],
            env=environment, timeout=60,
        )
    locale = {'locale': 'en-US'} if url == '/vm-visualizer/04/' else {}
    context = browser.new_context(**locale, viewport={'width': 1000, 'height': 600}, accept_downloads=False,
                                  service_workers='block', reduced_motion='reduce')
    try:
        context.route('**/*', allow_dashboard_reads)
        page = context.new_page()
        scene_packets = []
        if url == '/vm-visualizer/04/':
            def watch_scene(ws):
                if '/vm-visualizer/04' in ws.url:
                    ws.on('framereceived', lambda _: scene_packets.append(True) if len(scene_packets) < 40 else None)
            page.on('websocket', watch_scene)
        if image_file:
            response = context.request.get(ORIGIN + url, timeout=12000, max_redirects=0)
        else:
            response = page.goto(ORIGIN + url + ('?scene=1' if url == '/vm-visualizer/04/' else ''), wait_until='domcontentloaded', timeout=12000)
        if not response or not response.ok:
            raise ValueError('Output returned an unsuccessful response')
        if url == '/vm-visualizer/04/':
            page.wait_for_function('Number(document.documentElement.dataset.renderFps) > 0', timeout=18000)
            for _ in range(40):
                if len(scene_packets) >= 36:
                    break
                page.wait_for_timeout(500)
            else:
                raise ValueError('No continuous pose stream from the native policy')
        # Browsers apply the catalog's document CSP to a top-level image viewer.
        # Decode the published bytes as an image, as the constellation itself does.
        mime = response.headers.get('content-type', '').split(';')[0]
        if mime in ('image/png', 'image/jpeg', 'image/webp', 'image/svg+xml'):
            encoded = base64.b64encode(response.body()).decode('ascii')
            if not image_file:
                page = context.new_page()
            page.set_content('<style>body{margin:0;background:#10151c}img{width:100vw;height:100vh;object-fit:contain}</style>'
                             f'<img alt="Published figure" src="data:{mime};base64,{encoded}">')
            page.wait_for_function('document.images[0].naturalWidth > 0', timeout=5000)
            usable = page.evaluate('''() => {
              const sample = document.createElement('canvas');
              sample.width = 128; sample.height = 72;
              const ctx = sample.getContext('2d');
              ctx.drawImage(document.images[0], 0, 0, 128, 72);
              const pixels = ctx.getImageData(0, 0, 128, 72).data;
              const colors = new Map();
              for (let i = 0; i < pixels.length; i += 4) {
                const rgb = pixels[i] * 65536 + pixels[i+1] * 256 + pixels[i+2];
                colors.set(rgb, (colors.get(rgb) || 0) + 1);
              }
              return colors.size >= 24 && Math.max(...colors.values()) < 128 * 72 * .985;
            }''')
            if not usable:
                raise ValueError('Published figure is nearly uniform')
        page.wait_for_function(READY, timeout=8000)
        with suppress(Error):
            page.wait_for_load_state('networkidle', timeout=1800)
        # A worker page can have a broken control and still publish a usable table or plot.
        # Keep its own warning visible and verify there is substantive content beyond it.
        page.wait_for_function(READY, timeout=2500)
        return page.screenshot(type='jpeg', quality=77, timeout=6000)
    finally:
        context.close()


def alternate_outputs(ident, task):
    """Pick a real image or report owned by this worker and this publication."""
    if not re.fullmatch(r'job-\d+', task or ''):
        return []
    with urlopen(ORIGIN + '/api/work/' + ident + '/' + task, timeout=12) as response:
        files = json.load(response)['artifacts']
    priorities = {'preview.png': 0, 'analysis.png': 1, 'detail.png': 2, 'report.md': 4, 'findings.md': 5}
    eligible = [f for f in files if f.get('latest') and ASSET.fullmatch(f.get('preview_url') or '')
                and 0 < f['size_bytes'] <= 8_000_000 and
                (f['kind'] == 'image' or f['path'] in ('report.md', 'findings.md'))]
    return sorted(eligible, key=lambda f: priorities.get(f['path'], 3))[:6]


def refresh(store, station):
    with urlopen(ORIGIN + '/api/output-status', timeout=20) as response:
        pending = jobs(store, json.load(response)['agents'], station)
    if not pending:
        return
    with sync_playwright() as playwright:
        if station:
            browser = playwright.chromium.launch(chromium_sandbox=True)
        else:
            browser = playwright.firefox.launch(firefox_user_prefs={
                'browser.chrome.site_icons': False, 'browser.chrome.favicons': False,
            })
        try:
            for _, ident, url, revision, task, image_file in pending:
                try:
                    artifact_path = None
                    try:
                        image = capture(browser, url, image_file)
                    except (Error, ValueError):
                        if url == '/vm-visualizer/04/':
                            raise
                        for alternate in alternate_outputs(ident, task):
                            if alternate['preview_url'] == url:
                                continue
                            try:
                                image = capture(browser, alternate['preview_url'], alternate['kind'] == 'image')
                            except (Error, ValueError):
                                continue
                            artifact_path = alternate['path']
                            break
                        else:
                            raise
                    digest = hashlib.sha256(image).hexdigest()
                    directory = store / ident
                    directory.mkdir(exist_ok=True)
                    dest = directory / (digest + '.jpg')
                    if not dest.exists():
                        save(dest, image)
                    metadata = store / (ident + '.json')
                    previous = load(metadata).get('digest', '')
                    if previous != digest and re.fullmatch(r'[a-f0-9]{64}', previous):
                        # An open dashboard may still be using the preceding catalog snapshot.
                        with suppress(FileNotFoundError):
                            os.utime(directory / (previous + '.jpg'), None)
                    record = dict(format=3, source=url, revision=revision, current_task=task, at=time.time(), digest=digest, artifact_path=artifact_path, checked_figure=bool(artifact_path))
                    save(metadata, json.dumps(record).encode())
                    for old in directory.glob('*.jpg'):
                        if old != dest and old.stat().st_mtime < time.time() - 3600:
                            old.unlink()
                    print(ident, 'captured', flush=True)
                except (Error, OSError, ValueError, subprocess.SubprocessError) as exc:
                    print(ident, 'deferred', type(exc).__name__, flush=True)
        finally:
            browser.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('store', type=Path)
    parser.add_argument('--station', action='store_true')
    args = parser.parse_args()
    refresh(args.store, args.station)
