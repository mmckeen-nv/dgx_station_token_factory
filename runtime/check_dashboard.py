"""Exercise the rendered platform dashboard and the same static assets a browser requests."""
import argparse
from html.parser import HTMLParser
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
from urllib.error import URLError
from urllib.request import urlopen


class Assets(HTMLParser):
    def __init__(self):
        super().__init__()
        self.urls = set()

    def handle_starttag(self, tag, attributes):
        attrs = dict(attributes)
        if tag == 'script' and attrs.get('src'):
            self.urls.add(attrs['src'])
        elif tag == 'link' and attrs.get('rel') == 'stylesheet':
            self.urls.add(attrs['href'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('platform', choices=('linux', 'windows'))
    parser.add_argument('root', type=Path, help='Fresh directory rendered using --isolated')
    args = parser.parse_args()
    root = args.root.resolve()
    if not (root / 'release.json').is_file():
        parser.error('Render an isolated runtime first')
    import json
    receipt = json.loads((root / 'release.json').read_text())
    if receipt.get('platform') != args.platform or not receipt.get('isolated'):
        parser.error('This check requires a matching isolated release')
    with socket.socket() as sock:
        sock.bind(('localhost', 0))
        port = sock.getsockname()[1]
    env = dict(os.environ, SPHERE_PORT=str(port), SPHERE_EVENTS_PORT='0', SWARM_SOURCE='http://localhost:0')
    if args.platform == 'linux':
        directory = root / 'work/sphere-dashboard'
        command = ['node', '-e', "require('./server.cjs').createServer().listen(Number(process.env.SPHERE_PORT),'localhost')"]
    else:
        directory = root / 'srv'
        command = [sys.executable, str(directory/'dev_host.py')]
    process = subprocess.Popen(command, env=env, cwd=directory)
    try:
        base = f'http://localhost:{port}'
        for _ in range(100):
            if process.poll() is not None:
                raise RuntimeError(f'Dashboard exited with status {process.returncode}')
            try:
                with urlopen(base, timeout=2) as response:
                    page = response.read().decode()
                break
            except URLError:
                time.sleep(.1)
        else:
            raise RuntimeError('Dashboard failed to become ready')
        assets = Assets()
        assets.feed(page)
        if (f'data-station="{args.platform}"' not in page or 'id="worker-output-dialog"' not in page
                or '/live-work.js' not in assets.urls or any(url.split('?')[0] == '/sphere.js' for url in assets.urls)):
            raise RuntimeError('Dashboard did not return the constellation')
        for url in sorted(assets.urls):
            if not url.startswith('/') or url.startswith('//'):
                raise ValueError('Unexpected nonlocal dashboard dependency: '+url)
            with urlopen(base+url, timeout=5) as response:
                body = response.read()
                if not body or response.headers.get_content_type() == 'text/html':
                    raise RuntimeError(f'Dashboard asset unavailable: {url}')
        print(f'{args.platform}: constellation HTML and {len(assets.urls)} script/style responses verified')
    finally:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


if __name__ == '__main__':
    main()
