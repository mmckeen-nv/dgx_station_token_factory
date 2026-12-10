"""Private site choices shared by the installer and Switchyard enrollment."""
from getpass import getpass
from urllib.parse import urlsplit
import re

NOTICE = 'Agent/Workload customization is not available in this deployment. After deployment leverage your agent to change workloads OR change them manually.'
WARNING = 'The default OpenShell Controller password is "password". Change it after deployment in the controller UI at /setup-account.'
PRESETS = {'linux': 'Beam / Muse-Glimmer on dual Linux DGX Stations', 'windows': 'GLM 5.3 Flash on Windows ARM'}
SLOTS = ('glm', 'glm_flash', 'kimi', 'deepseek', 'nemotron')


def validate(cfg):
    if cfg.get('sandbox_agents', 'all') != 'all':
        raise ValueError(NOTICE)
    opts = cfg.get('inference', {'preset': 'default'})
    preset = opts['preset']
    if preset not in ('default', 'custom'):
        raise ValueError('Choose default or custom inference')
    key = opts.get('api_key', '')
    if not isinstance(key, str) or any(ord(c) < 33 or ord(c) > 126 for c in key):
        raise ValueError('Invalid provider API key')
    if preset == 'custom':
        uri = urlsplit(opts['base_url'])
        if (not uri.hostname or uri.username or uri.password or uri.query or uri.fragment
                or uri.scheme not in ('https', 'http') or '\\' in opts['base_url']
                or any(ord(c) < 33 for c in opts['base_url'])
                or (uri.scheme == 'http' and uri.hostname not in ('localhost','127.0.0.1','::1'))):
            raise ValueError('Supply an HTTPS provider API base URL, or a loopback HTTP URL')
        models = opts['models']
        if not key or not isinstance(models,list) or not 1 <= len(models) <= len(SLOTS) or not all(
                isinstance(m,str) and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._:/-]{0,190}',m) for m in models) or len(set(models)) != len(models):
            raise ValueError('Custom routing requires an API key and one to five unique model IDs')
        if opts['policy'] not in ('escalation','overflow','provider-first') or opts['balance'] not in ('priority','capacity'):
            raise ValueError('Invalid Switchyard policy')
        if not 1 <= opts['concurrency'] <= 30 or not 512 <= opts['output_tokens'] < opts['context_tokens'] <= 4194304:
            raise ValueError('Invalid provider limits')
    password = cfg.get('controller_password','password')
    if not isinstance(password,str) or len(password)<8 or password!=password.strip() or any(ord(c)<32 for c in password):
        raise ValueError('Controller password needs at least eight characters and no control characters or outer whitespace')
    return opts


def ask_linux():
    print(PRESETS['linux'])
    print(NOTICE)
    preset = input('Inference setup [default/custom] (default): ').strip().lower() or 'default'
    opts = {'preset':preset}
    if preset == 'default':
        opts['api_key'] = getpass('NVIDIA Inference Hub API key for external inference (Enter for local only): ')
    elif preset == 'custom':
        opts['base_url'] = input('OpenAI-compatible provider API base URL including its API path: ').strip().rstrip('/')
        opts['api_key'] = getpass('Provider API key: ')
        opts['models'] = [m.strip() for m in input('Model IDs in preferred order, comma-separated (1–5): ').split(',')]
        opts['policy'] = input('Use provider for difficult work (escalation), also on local load (overflow), or before local models (provider-first) [overflow]: ').strip() or 'overflow'
        opts['balance'] = input('Within the eligible provider pool, prefer listed order (priority) or spare capacity (capacity) [capacity]: ').strip() or 'capacity'
        opts['concurrency'] = int(input('Maximum concurrent hosted requests [8]: ') or '8')
        opts['context_tokens'] = int(input('Smallest supported total context among these models [131072]: ') or '131072')
        opts['output_tokens'] = int(input('Supported output token budget [8192]: ') or '8192')
    print(WARNING)
    cfg={'inference':opts,'controller_password':getpass('Controller password (Enter for password): ') or 'password'}
    validate(cfg)
    return cfg
