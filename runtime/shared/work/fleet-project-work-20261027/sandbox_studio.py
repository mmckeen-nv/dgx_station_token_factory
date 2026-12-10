"""Identify a sandbox presentation whose inputs match the current catalog snapshot."""
import json
import re
from collections.abc import Callable, Mapping
from pathlib import PurePosixPath

EVIDENCE = {
    'hermes-07','hermes-08','hermes-09','hermes-10','opencode-01','opencode-02',
    'opencode-03','opencode-04','opencode-06','openclaw-01','openclaw-02','openclaw-03','openclaw-07',
}
CAD = {'openclaw-05','openclaw-06','opencode-07'}

def verified_sandbox_studio(worker: str, task: str, hashes: Mapping[str,str],
                            read_metadata: Callable[[str], bytes | None]) -> str | None:
    if not isinstance(task,str) or not re.fullmatch(r'job-\d{6}',task):
        return None
    if worker in EVIDENCE:
        folder,proof='evidence-studio','config.json'
    elif worker in CAD:
        folder,proof='manufacturing-studio','models.json'
    elif worker=='opencode-05':
        folder,proof='radio-studio','proof.json'
    else:
        return None
    entry=folder+'/index.html'
    if entry not in hashes:
        return None

    def matches(path: object, digest: object) -> bool:
        if not isinstance(path,str) or not isinstance(digest,str) or not re.fullmatch(r'[0-9a-f]{64}',digest):
            return False
        p=PurePosixPath(path)
        return (p.as_posix()==path and not p.is_absolute() and '..' not in p.parts
                and '\\' not in path and hashes.get(path)==digest)

    try:
        name=folder+'/'+proof
        if name not in hashes:
            return None
        raw=read_metadata(name)
        if not raw or len(raw)>300_000:
            return None
        import hashlib
        if not matches(name,hashlib.sha256(raw).hexdigest()):
            return None
        doc=json.loads(raw)
        if doc['worker']!=worker or doc['task']!=task or doc['operator_presentation'] is not True:
            return None
        sources=doc['sources']
        if not isinstance(sources,dict) or not 1<=len(sources)<=160:
            return None
        if worker in EVIDENCE:
            if not all(matches(r['source_path'],r['source_sha256']) and matches(folder+'/'+r['path'],r['sha256']) for r in sources.values()):
                return None
        elif not all(matches(p,h) for p,h in sources.items()):
            return None
        if not matches(entry,doc['entry_sha256']):
            return None
        return entry
    except (OSError,KeyError,TypeError,AttributeError,ValueError):
        return None
