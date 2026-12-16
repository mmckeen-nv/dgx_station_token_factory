"""Check the real LAN origin, TLS and access boundary without operator credentials."""
import argparse
import http.client
import json
import ssl
from urllib.parse import urlsplit
from pathlib import Path
import time


def check(base, certificate=None, redirect_overview=False):
    uri=urlsplit(base)
    if uri.scheme!='http' or uri.port!=3110 or uri.username or uri.password or uri.path not in ('','/') or uri.query or uri.fragment:
        raise ValueError('Supply the LAN overview URL on port 3110')
    def get(client, path):
        try:
            client.request('GET',path)
            response=client.getresponse()
            return response.status,response.getheader('Location',''),response.read(4<<20)
        finally:
            client.close()
    code,location,body=get(http.client.HTTPConnection(uri.hostname,3110,timeout=8),'/')
    if redirect_overview:
        if code!=302 or location!=f'https://{uri.hostname}:24400/':
            raise RuntimeError('Missing HTTPS redirect on the LAN listener')
        code,_,body=get(http.client.HTTPConnection('127.0.0.1',3110,timeout=8),'/')
    if code!=200 or b'worker-output-dialog' not in body:
        raise RuntimeError('Overview not reachable at the configured LAN address')
    context=ssl.create_default_context(cafile=str(certificate) if certificate else None)
    def secure(path):
        return get(http.client.HTTPSConnection(uri.hostname,24400,timeout=8,context=context),path)
    status,location,_=secure('/')
    if status not in (302,303,307,308) or urlsplit(location).path!='/__operator/login':
        raise RuntimeError('Expected operator login redirect')
    code,_,body=secure('/__operator/login')
    if code!=200 or b'password' not in body: raise RuntimeError('Missing operator login form')
    if secure('/native-agent?id=ubuntu-01')[0] not in (401,403,302,303,307,308):
        raise RuntimeError('Anonymous session unexpectedly accepted by gateway')
    print('Overview, TLS, operator login form and unauthenticated boundary verified')


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('url')
    parser.add_argument('--redirect-overview',action='store_true')
    parser.add_argument('--certificate',type=Path)
    args=parser.parse_args()
    for attempt in range(30):
        try:
            check(args.url,args.certificate,args.redirect_overview)
            break
        except (OSError,RuntimeError) as exc:
            if attempt==29 or isinstance(exc,ssl.SSLError):raise
            time.sleep(2)
