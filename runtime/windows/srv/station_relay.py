"""WSL2 NAT: route only to the two adapter-bound Windows relays.

Resolve the current gateway on each request (never retry a submitted turn).
Keep model traffic out of environment HTTP proxies and user curl configs.
"""
import ipaddress
import json
import subprocess
import sys

LOCAL, HOSTED = 18114, 18115


def gateway():
    routes = json.loads(subprocess.check_output(
        ['/usr/sbin/ip', '-j', '-4', 'route', 'show', 'default'], timeout=3))
    if not routes:
        raise RuntimeError('No WSL default IPv4 route')
    route = min(routes, key=lambda r: r.get('metric', 0))
    ip = ipaddress.IPv4Address(route['gateway'])
    if not any(ip in ipaddress.IPv4Network(n) for n in ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16')):
        raise RuntimeError('Expected a private WSL NAT gateway')
    return str(ip)


def url(hosted=False, path='/v1/chat/completions'):
    return f'http://{gateway()}:{HOSTED if hosted else LOCAL}{path}'


def curl():
    return ['/usr/bin/curl', '-q', '--noproxy', '*', '--connect-timeout', '5', '-sS']


def probe(hosted=False):
    for cloud in ([False, True] if hosted else [False]):
        subprocess.run(curl() + ['--fail', '--max-time', '10', '--output', '/dev/null',
                                 url(cloud, '/health')], check=True)
    # Exercise a real local generation from the same service environment.
    data = dict(model='glm-5.3-flash-nvfp4', max_tokens=32, stream=True,
                messages=[dict(role='user', content='Reply with OK.')])
    out = subprocess.check_output(curl() + ['-fN', '--max-time', '120', '-H',
        'Content-Type: application/json', '-H', 'x-switchyard-origin: installer-local-check',
        '--data-binary', '@-', url()], input=json.dumps(data), text=True)
    frames = [line[5:].strip() for line in out.splitlines() if line.startswith('data:')]
    if not frames or frames[-1] != '[DONE]' or not any(
            any(c.get('delta', {}).get(k) for k in ('content', 'reasoning', 'reasoning_content'))
            for f in frames[:-1] for c in json.loads(f).get('choices', [])):
        raise RuntimeError('Switchyard did not complete a local generation')


if __name__ == '__main__':
    probe('--hosted' in sys.argv)
