"""Capture bounded, static thumbnails of published worker views for the rotating fleet."""
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import time
from urllib.request import Request, urlopen

from PIL import Image, ImageStat

DASH = 'http://__DGX_LOOPBACK__:3110'
STORE = Path.home() / 'work' / 'constellation-card-previews'
STORE.mkdir(exist_ok=True)

def api(url, data=None, method=None, timeout=25):
    payload = None if data is None else json.dumps(data).encode()
    req = Request(url, payload, {'Content-Type':'application/json'}, method=method)
    with urlopen(req, timeout=timeout) as stream:
        return json.load(stream)

def capture_all():
    rows = api(DASH+'/api/output-status')['agents']
    def metadata(row):
        path = STORE / (row['id']+'.json')
        try:
            return json.loads(path.read_text())
        except (FileNotFoundError, ValueError):
            return {}
    tasks=[]
    for row in rows:
        ident=row['id']
        if not re.fullmatch(r'(windows|ubuntu|hermes|opencode|openclaw)-\d\d',ident):
            continue
        p=row.get('preview') or {}
        rev=p.get('revision') or row['revision']
        old=metadata(row)
        if old.get('format')==2 and old.get('revision')==rev and old.get('current_task')==row['current_task'] and ident!='windows-01':
            continue
        tasks.append((old.get('at',0),ident,rev,row))
    if not tasks:
        return
    with socket.socket() as sock:
        sock.bind(('__DGX_LOOPBACK__',0))
        port=sock.getsockname()[1]
    endpoint='http://__DGX_LOOPBACK__:'+str(port)
    env=dict(os.environ,MOZ_HEADLESS='1',LIBGL_ALWAYS_SOFTWARE='1')
    driver=subprocess.Popen(['/snap/bin/geckodriver','--host','__DGX_LOOPBACK__','--port',str(port)],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        for _ in range(80):
            try:
                api(endpoint+'/status',timeout=1);break
            except OSError:
                time.sleep(.12)
        caps={'browserName':'firefox','pageLoadStrategy':'eager','moz:firefoxOptions':{'args':['-headless'],'prefs':{'media.autoplay.default':5,'browser.cache.disk.enable':False}}}
        sid=api(endpoint+'/session',{'capabilities':{'alwaysMatch':caps}})['value']['sessionId']
        session=endpoint+'/session/'+sid
        api(session+'/timeouts',{'pageLoad':16000,'script':4000})
        api(session+'/window/rect',{'width':1280,'height':800})
        def js(script):
            return api(session+'/execute/sync',{'script':script,'args':[]})['value']
        for _,ident,rev,row in sorted(tasks):
            try:
                api(session+'/url',{'url':DASH+'/result-preview.html?agent='+ident+'&interactive=1'})
                expected=(row.get('preview') or {}).get('url','')
                for _ in range(40):
                    state=js("""const f=document.querySelector('#lab:not([hidden])'),p=document.querySelector('#picture:not([hidden])');
                      if(document.querySelector('#packed')?.textContent.includes('shipped'))return 'factory';
                      if(document.querySelector('#radio-map:not([hidden]) canvas'))return 'radio';
                      return p?.naturalWidth?p.getAttribute('src'):f?.getAttribute('src')||'';""")
                    if state:break
                    time.sleep(.2)
                if not state or (state not in ('radio','factory') and state.split('?')[0]!=expected):
                    continue
                time.sleep(1.3)
                frame=js("return document.querySelector('#lab:not([hidden])')")
                if frame and state not in ('radio','factory'):
                    api(session+'/frame',{'id':frame})
                    try:
                        visible=js("""return !!document.body && document.readyState!=='loading' &&
                           !document.querySelector('#publication-runtime-error')?.innerText?.trim() &&
                           !!(document.querySelector('canvas,svg,video,table,button,img') ||
                              document.body.innerText.trim().length>100) &&
                           !/^(502 Bad Gateway|Service Unavailable|Not Found)$/i.test(document.title);""")
                    finally:api(session+'/frame',{'id':None})
                    if not visible:continue
                raw=base64.b64decode(api(session+'/screenshot')['value'])
                picture=Image.open(io.BytesIO(raw)).convert('RGB')
                picture.thumbnail((800,510))
                if max(ImageStat.Stat(picture).stddev)<12:continue
                buf=io.BytesIO();picture.save(buf,'JPEG',quality=83,optimize=True)
                data=buf.getvalue();digest=hashlib.sha256(data).hexdigest()
                directory=STORE/ident;directory.mkdir(exist_ok=True)
                target=directory/(digest+'.jpg')
                target.write_bytes(data)
                path=STORE/(ident+'.json');tmp=path.with_suffix('.tmp')
                tmp.write_text(json.dumps(dict(format=2,revision=rev,current_task=row['current_task'],at=time.time(),digest=digest)))
                tmp.replace(path)
                for other in directory.glob('*.jpg'):
                    if other!=target and time.time()-other.stat().st_mtime>120:other.unlink()
                print(ident,'captured',flush=True)
            except (OSError,ValueError,KeyError) as err:
                print(ident,'deferred',type(err).__name__,flush=True)
        api(session,method='DELETE',timeout=8)
    finally:
        driver.terminate()
        try:driver.wait(timeout=4)
        except subprocess.TimeoutExpired:driver.kill()
if __name__=='__main__':capture_all()
