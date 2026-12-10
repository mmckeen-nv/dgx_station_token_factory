"""Loopback-only guest package egress, carried by the VM's SSH tunnel."""
import http.server,socket,select,urllib.parse
ALLOWED=('ubuntu.com','debian.org','pypi.org','pythonhosted.org','github.com','githubusercontent.com','githubassets.com','objects.githubusercontent.com','deepchemdata.s3-us-west-1.amazonaws.com','s3.amazonaws.com','opentopography.s3.sdsc.edu')
class Proxy(http.server.BaseHTTPRequestHandler):
 def log_message(self,*args):pass
 def do_CONNECT(self):self.forward(True)
 def do_GET(self):self.forward(False)
 def do_HEAD(self):self.forward(False)
 def forward(self,tunnel):
  try:
   u=urllib.parse.urlsplit('https://'+self.path if tunnel else self.path);host=u.hostname;port=u.port or (443 if tunnel else 80)
   if not host or not any(host==d or host.endswith('.'+d) for d in ALLOWED) or port not in (80,443):self.send_error(403,'Package source not allowed');return
   upstream=socket.create_connection((host,port),20);upstream.settimeout(120)
   if tunnel:self.send_response(200,'Connection established');self.end_headers()
   else:
    target=urllib.parse.urlunsplit(('', '',u.path or '/',u.query,''));headers={k:v for k,v in self.headers.items() if k.lower() not in ('proxy-connection','proxy-authorization','connection')};headers['Connection']='close';upstream.sendall((f'{self.command} {target} HTTP/1.1\r\n'+''.join(f'{k}: {v}\r\n' for k,v in headers.items())+'\r\n').encode())
   with upstream:
    sockets=[self.connection,upstream]
    while True:
     ready,_,_=select.select(sockets,[],[],120)
     if not ready:break
     for source in ready:
      data=source.recv(65536)
      if not data:return
      (upstream if source is self.connection else self.connection).sendall(data)
  except (OSError,ValueError):self.close_connection=True
class Server(http.server.ThreadingHTTPServer):daemon_threads=True
if __name__=='__main__':Server(('__DGX_LOOPBACK__',19080),Proxy).serve_forever()
