"""Connect the authenticated Windows AEC guest to its own Station worker socket."""
from desktop_turn import fit_conversation, prepare as prepare_native_cycle
import hmac
import json
import os
import socket
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

SOCKET = os.environ.get('GUEST_MODEL_SOCKET', '__DGX_STATE_ROOT__/workers/ubuntu-01/state/model.sock')
MAX = 1048576
TOKEN = Path(os.environ.get('GUEST_TOKEN_FILE') or os.environ['AEC_TOKEN_FILE']).read_text().strip()
if len(TOKEN) < 32:raise ValueError('Missing AEC credential')
class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def reply(self,status,obj):
        raw=json.dumps(obj).encode()
        self.send_response(status)
        self.send_header('Content-Type','application/json')
        self.send_header('Content-Length',str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)
    def permitted(self):
        if hmac.compare_digest(self.headers.get('Authorization',''),'Bearer '+TOKEN):return True
        self.reply(401,{'error':'Guest credential required'})
        return False
    def do_GET(self):
        if not self.permitted():return
        if self.path!='/v1/models':return self.reply(404,{'error':'Unknown path'})
        self.reply(200,{'object':'list','data':[{'id':'station-auto','object':'model','owned_by':'station','max_model_len':131072}]})
    def do_POST(self):
        if not self.permitted():return
        if self.path!='/v1/chat/completions':return self.reply(404,{'error':'Unknown path'})
        if Path('__DGX_SERVICE_ROOT__/state/PAUSE').exists():return self.reply(503,{'error':'Station work paused'})
        started=False
        try:
            size=int(self.headers.get('Content-Length','0'))
            if not 0<size<16*1024*1024:return self.reply(413,{'error':'Invalid request size'})
            body=json.loads(self.rfile.read(size))
            if not isinstance(body,dict) or not isinstance(body.get('messages'),list):return self.reply(400,{'error':'Expected chat messages'})
            help_text = (
                'Windows AEC guest tool reference: C:/AEC/cad-call.cmd accepts your own FreeCAD '
                'Python on stdin or a filename and returns the live GUI receipt in that single terminal call. '
                'App is FreeCAD and Gui is FreeCADGui. You can pipe a Bash heredoc to this command. '
                'Use C:/AEC/freecad_modeling.md and C:/AEC/freecad_validation.md for the original '
                'project conventions. The current toolset exposes native CAD geometry and viewport '
                'controls. You can use them directly without a separate vision service.'
            )
            if 'GUEST_TOOL_REFERENCE' in os.environ:
                help_text=Path(os.environ['GUEST_TOOL_REFERENCE']).read_text().strip()
            prepare_native_cycle(body, 'cfd')
            messages=body['messages']
            if messages and messages[0].get('role')=='system' and isinstance(messages[0].get('content'),str):
                messages[0]['content']+='\n\n'+help_text
            else:
                messages.insert(0,{'role':'system','content':help_text})
            fit_conversation(body, MAX)
            raw=json.dumps(body,separators=(',',':'),ensure_ascii=False).encode()
            if len(raw)>=MAX:return self.reply(413,{'error':'Request too large'})
            with socket.socket(socket.AF_UNIX) as sock:
                sock.settimeout(665)
                sock.connect(SOCKET)
                sock.sendall(raw+b'\n')
                with sock.makefile('rb') as stream:
                    for line in stream:
                        item=json.loads(line)
                        if 'body' in item:
                            if not started:self.reply(item['status'],item['body'])
                            return
                        if item.get('stream'):
                            self.send_response(200)
                            self.send_header('Content-Type','text/event-stream')
                            self.send_header('Cache-Control','no-store')
                            self.end_headers()
                            started=True
                        if 'sse' in item and started:
                            self.wfile.write(item['sse'].encode())
                            self.wfile.flush()
                        if item.get('done'):return
            if not started:self.reply(502,{'error':'Worker socket closed'})
        except (BrokenPipeError,ConnectionResetError):pass
        except (ValueError,TypeError):
            if not started:self.reply(400,{'error':'Invalid JSON or length'})
        except OSError:
            if not started:self.reply(503,{'error':'Guest broker unavailable'})
if __name__=='__main__':ThreadingHTTPServer(('__DGX_LOOPBACK__',int(os.environ.get('GUEST_BROKER_PORT','39108'))),Handler).serve_forever()
