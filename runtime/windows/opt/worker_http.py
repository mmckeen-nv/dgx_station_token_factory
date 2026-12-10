"""In-sandbox OpenAI endpoint. A worker-specific Unix socket is the only egress."""
import json,socket
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
class Handler(BaseHTTPRequestHandler):
 def log_message(self,*a):pass
 def send(self,status,data):
  b=json.dumps(data).encode();self.send_response(status);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(b)));self.end_headers();self.wfile.write(b)
 def do_GET(self):self.send(200,{'object':'list','data':[{'id':'glm-5.3-flash-nvfp4','object':'model','owned_by':'local'}]})
 def do_POST(self):
  if self.path!='/v1/chat/completions':return self.send(404,{'error':'Only local chat completions are available'})
  size=int(self.headers.get('Content-Length',0))
  if size>1048576:return self.send(413,{'error':'Request too large'})
  try:
   data=json.loads(self.rfile.read(size))
   with socket.socket(socket.AF_UNIX) as s:
    s.settimeout(660);s.connect('/run/worker-control/model.sock');s.sendall(json.dumps(data).encode()+b'\n');reader=s.makefile('r');response=json.loads(reader.readline())
    if not response.get('stream'):return self.send(response['status'],response['body'])
    self.send_response(200);self.send_header('Content-Type','text/event-stream');self.send_header('Cache-Control','no-cache');self.end_headers()
    for line in reader:
     part=json.loads(line)
     if part.get('done'):break
     if 'sse' in part:self.wfile.write(part['sse'].encode());self.wfile.flush()
     elif part.get('body'):self.wfile.write(('data: '+json.dumps(part['body'])+'\n\ndata: [DONE]\n\n').encode());self.wfile.flush();break
  except (BrokenPipeError,ConnectionResetError):pass
if __name__=='__main__':ThreadingHTTPServer(('__DGX_LOOPBACK__',18111),Handler).serve_forever()
