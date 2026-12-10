"""Streaming reverse proxy for the local, read-only Gradio reader on Station."""
import http.client
import re
from urllib.parse import urlsplit, unquote

PREFIX = '/analysis/retrieval'


def handle(handler):
    url = urlsplit(handler.path)
    if url.path != PREFIX and not url.path.startswith(PREFIX+'/'):
        return False
    if url.path == PREFIX:
        handler.send_response(302)
        handler.send_header('Location',PREFIX+'/'+('?' + url.query if url.query else ''))
        handler.end_headers()
        return True
    suffix = url.path[len(PREFIX):]
    path = unquote(suffix)
    if '..' in path or '\\' in path or re.search(r'(?:^|/)(?:upload|file[=/]|proxy[=/]|component_server|dev/|custom_component|monitoring)', path, re.I):
        handler.send_error(403)
        return True
    host=handler.headers.get('Host','')
    headers={'Host':host,'X-Forwarded-Host':host,'X-Forwarded-Proto':'http'}
    for key in ('Content-Type','Content-Length','Accept','Origin','Accept-Encoding','If-None-Match'):
        if handler.headers.get(key):headers[key]=handler.headers[key]
    data=None
    if handler.command=='POST':
        size=int(handler.headers.get('Content-Length','0'))
        if (handler.headers.get('Origin') != 'http://'+host or not 0<=size<=131072 or
                handler.headers.get('Transfer-Encoding') or not headers.get('Content-Type','').startswith('application/json')):
            handler.send_error(403)
            return True
        data=handler.rfile.read(size)
    connection=http.client.HTTPConnection('__DGX_LOOPBACK__',17886,timeout=90)
    try:
        connection.request(handler.command,suffix+('?' + url.query if url.query else ''),body=data,headers=headers)
        response=connection.getresponse()
        handler.send_response(response.status)
        for name,value in response.getheaders():
            if name.lower() not in ('connection','transfer-encoding','server','date'):
                handler.send_header(name,value)
        handler.send_header('X-Content-Type-Options','nosniff')
        handler.end_headers()
        if handler.command!='HEAD':
            while chunk:=response.read1(65536):
                handler.wfile.write(chunk)
                handler.wfile.flush()
    except (ConnectionRefusedError,TimeoutError):
        handler.send_error(503,'Retrieval reader unavailable. Saved reports are in Outputs.')
    except (ConnectionResetError,BrokenPipeError):
        pass
    finally:
        connection.close()
    return True
