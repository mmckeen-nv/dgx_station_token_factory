"""Ask local Muse about the entire currently visible Windows-01 factory window."""
import argparse
import base64
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import time
import uuid
import urllib.error
import urllib.request


STATE = Path('/home/worker/factory-state')
TOOLS = Path(__file__).resolve().parent


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def ask(question):
    worker = json.loads((STATE/'instance.json').read_text(encoding='utf-8-sig'))
    ctl = json.loads((STATE/'control.json').read_text(encoding='utf-8-sig'))
    if worker['id'] != 'windows-01' or not ctl.get('enabled') or ctl.get('human_control'):
        raise ValueError('Windows-01 is held or under human control')
    if not 5 <= len(question.strip()) <= 700:
        raise ValueError('Supply your own visual question (5–700 characters)')
    output = subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass',
        '-File',str(TOOLS/'capture_factory.ps1'),'-FloorOnly'], capture_output=True,text=True, timeout=40)
    if output.returncode:
        raise ValueError(output.stderr.strip()[:300] or 'Could not capture the currently visible campus')
    meta = json.loads(output.stdout)
    source = STATE/'factory-campus-crop.jpg'
    if Path(meta['file']).resolve()!=source.resolve():
        raise ValueError('Invalid crop returned by window capture')
    photo = source.read_bytes()
    if len(photo)>2*1024*1024 or max(meta['width'],meta['height'])>2048 or photo[:2]!=b'\xff\xd8':
        raise ValueError('Unexpected screenshot size or encoding')
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    local=opener.open('http://__DGX_LOOPBACK__:8765/api/factory-live',timeout=10)
    with local:
        s=json.load(local)
    image_hash=hashlib.sha256(photo).hexdigest()
    request_id=str(uuid.uuid4())
    request={'request_id':request_id,'image_sha256':image_hash,'question':question}
    endpoint=worker['endpoint'].rstrip('/')
    auth={'Authorization':'Bearer '+worker['token'],'Content-Type':'application/json'}
    for path,content in [('factory-vision/input.jpg',photo),
                         ('factory-vision/question.json',json.dumps(request).encode())]:
        envelope={'task':'job-000000','path':path,'sha256':hashlib.sha256(content).hexdigest(),
                  'content':base64.b64encode(content).decode('ascii')}
        req=urllib.request.Request(endpoint+'/api/artifact',data=json.dumps(envelope).encode(),headers=auth)
        with opener.open(req,timeout=15) as r:
            ack=json.load(r)
        if not ack.get('ok') or ack.get('sha256')!=envelope['sha256']:
            raise ValueError('Worker-scoped image transport did not verify the upload')
    deadline=time.monotonic()+150
    while time.monotonic()<deadline:
        req=urllib.request.Request(endpoint+'/api/factory-view',headers=auth)
        try:
            with opener.open(req,timeout=8) as r:
                response=json.load(r).get('factory_vision_result') or {}
        except urllib.error.HTTPError as error:
            if error.code!=404:
                raise
            with opener.open('http://__DGX_LOOPBACK__:8765/api/factory-live',timeout=10) as r:
                response=json.load(r).get('factory_vision_result') or {}
        if response.get('request_id')==request_id and response.get('image_sha256')==image_hash:
            if response.get('error'):
                raise ValueError(str(response['error'])[:300])
            answer=response.get('answer')
            if isinstance(answer,str) and answer.strip():break
        time.sleep(2)
    else:
        raise ValueError('Local vision has not replied within 150 seconds; request ID '+request_id)
    result={'captured_utc':meta['captured_utc'],'observed_utc':datetime.now(timezone.utc).isoformat(),
        'layout':s['layout'],'sim_seconds':s['time'],'model':response.get('model','local Muse-Glimmer'),'request_id':request_id,
        'crop_sha256':hashlib.sha256(photo).hexdigest(),'crop_width':meta['width'],'crop_height':meta['height'],
        'question':question,'observation':answer.strip()}
    receipt=STATE/'factory-vision-latest.json';temp=receipt.with_suffix('.next')
    temp.write_text(json.dumps(result,indent=2),encoding='utf-8');temp.replace(receipt)
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('question', help='A visual question about the floor you are diagnosing')
    options=parser.parse_args()
    try:
        print(json.dumps(ask(options.question),ensure_ascii=True))
    except (OSError,ValueError,subprocess.TimeoutExpired) as error:
        parser.exit(2, str(error)+'\n')
