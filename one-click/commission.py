"""Commission a disposable native worker; persist only the provenance of its tool calls."""
import hashlib
import html.parser
import ipaddress
import json
import os
from pathlib import Path
import signal
import subprocess
import tempfile
import uuid
import urllib.parse
import urllib.request


def write_json(path, value):
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_text(json.dumps(value, indent=2) + '\n', encoding='utf-8')
    tmp.replace(path)


class VisibleText(html.parser.HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        if tag in ('script', 'style', 'head'):
            self.hidden += 1

    def handle_endtag(self, tag):
        if tag in ('script', 'style', 'head'):
            self.hidden = max(0, self.hidden - 1)

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def local_model_url(endpoint):
    uri = urllib.parse.urlsplit(endpoint)
    local = uri.hostname == 'localhost'
    if not local:
        try:
            local = ipaddress.ip_address(uri.hostname or '').is_loopback
        except ValueError:
            local = False
    if uri.scheme != 'http' or not local or uri.path.rstrip('/') != '/v1' or uri.username or uri.query or uri.fragment:
        raise ValueError('The rehearsal requires a loopback /v1 endpoint.')
    return endpoint.rstrip('/')


def commission(base, binary, endpoint, model):
    url = local_model_url(endpoint)
    with urllib.request.urlopen(url + '/models', timeout=10) as r:
        if model not in {m['id'] for m in json.load(r)['data']}:
            raise ValueError('Requested local model is absent.')
    session_root = Path(tempfile.mkdtemp(prefix='run-', dir=base))
    work = session_root / 'work'
    work.mkdir()
    batch = uuid.uuid4().hex
    units = [int(batch[i:i+2], 16) + 1 for i in (0, 2, 4, 6)]
    write_json(work/'batch.json', {'batch': batch, 'completed_units': units})
    model_name = 'station/' + model
    config = {'enabled_providers': ['station'], 'model': model_name, 'small_model': model_name,
              'provider': {'station': {'npm': '@ai-sdk/openai-compatible', 'name': 'Local station',
                  'options': {'baseURL': url, 'apiKey': uuid.uuid4().hex}, 'models': {model: {'name': model}}}},
              'permission': {'*': 'deny', 'read': 'allow', 'edit': 'allow', 'external_directory': 'deny'}}
    env = {k:v for k,v in os.environ.items() if k in ('PATH','LANG','LC_ALL','LD_LIBRARY_PATH','TMPDIR')}
    for key, folder in [('HOME','home'),('XDG_CONFIG_HOME','config'),('XDG_DATA_HOME','data'),('XDG_CACHE_HOME','cache'),('XDG_STATE_HOME','state')]:
        value = session_root/folder
        value.mkdir(mode=0o700)
        env[key] = str(value)
    env.update(OPENCODE_CONFIG_CONTENT=json.dumps(config), OPENCODE_DISABLE_MODELS_FETCH='1',
               OPENCODE_DISABLE_AUTOUPDATE='1', OPENCODE_DISABLE_DEFAULT_PLUGINS='1')
    prompt = ('Read batch.json using the read tool. Add the four completed_units. Use the write or edit tool to create '
              'index.html here. Show the exact batch identifier and the numeric total in visible body text. '
              'Produce a small offline HTML report. Finish after saving it.')
    with tempfile.TemporaryFile() as trace, tempfile.TemporaryFile() as error:
        proc = subprocess.Popen([binary, 'run', '--format', 'json', '-m', model_name, prompt],
                                cwd=work, env=env, stdout=trace, stderr=error, start_new_session=True)
        try:
            code = proc.wait(timeout=300)
        except BaseException:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()
            raise
        trace.seek(0)
        calls = []
        sessions = set()
        failures = []
        for line in trace:
            try:
                event = json.loads(line)
            except ValueError:
                continue
            part = event.get('part', {})
            if event.get('type') == 'error':
                failures.append(str(event.get('error',{}).get('name','error')))
            if event.get('sessionID'):
                sessions.add(event['sessionID'])
            if part.get('type')=='tool' and part.get('state',{}).get('status')=='completed':
                calls.append(part.get('tool'))
        if code or len(sessions)!=1 or 'read' not in calls or not {'edit','write','apply_patch'}.intersection(calls):
            error.seek(0)
            diagnostic = error.read(400).decode(errors='replace') if not sessions else ', '.join(failures)
            raise RuntimeError(f'Native agent failed qualification (exit {code}, tools {calls}, {diagnostic})')
    output = work / 'index.html'
    if output.is_symlink() or not output.is_file() or output.stat().st_size > 1024*1024:
        raise ValueError('Missing or invalid worker report')
    contents = output.read_bytes()
    parser = VisibleText()
    parser.feed(contents.decode('utf-8'))
    import re
    visible = ' '.join(parser.parts)
    if batch not in visible or not re.search(r'\b'+str(sum(units))+r'\b', visible):
        raise ValueError('Worker report failed the batch and total checks')
    return output, {'id': batch, 'session': sessions.pop(), 'model': model, 'tools': calls,
                    'units': units, 'total': sum(units), 'artifact_sha256': hashlib.sha256(contents).hexdigest()}
