"""Connect the authenticated Windows AEC guest to its own Station worker socket."""
from desktop_turn import fit_aec_context
from desktop_turn import fit_conversation, prepare as prepare_native_cycle
import hmac
import json
import os
import socket
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

SOCKET = '__DGX_STATE_ROOT__/workers/ubuntu-01/state/model.sock'
MAX = 1048576
TOKEN = Path(os.environ['AEC_TOKEN_FILE']).read_text().strip()
if len(TOKEN) < 32:raise ValueError('Missing AEC credential')
def design_wakeup(message):
    content=message.get('content')
    return (message.get('role')=='user' and isinstance(content,str)
            and content.startswith('[Heartbeat') and 'Continue the original Cliff House design' in content)

def prepare_design_turn(body):
    messages=body['messages']
    # Match only the standing AEC commission. All operator turns and all
    # genuine tool observations remain available to the native conversation.
    if not messages or not design_wakeup(messages[-1]):return
    end=len(messages)-1
    begin=end
    while begin>=2 and design_wakeup(messages[begin-2]):
        reply=messages[begin-1]
        text=reply.get('content')
        if (reply.get('role')!='assistant' or reply.get('tool_calls') or not isinstance(text,str)
                or not text.strip().lower().startswith('nothing has changed')):break
        begin-=2
    if begin<end:del messages[begin:end]
    messages[-1]=dict(messages[-1],content=messages[-1]['content']+'\nFor this design cycle, inspect the open FreeCAD document with a tool before deciding what to do. A previous final audit closes that revision only. Use the most recent verified model as the parent. Review an unaddressed circulation, threshold or access detail, measure it, and use your own design judgment. If the native tool fails, report its actual error.')
    # Only the first model step needs to inspect CAD. Subsequent tool-result
    # steps can use the normal automatic tool policy and finish the report.
    if body.get('tool_choice','auto')=='auto' and any(t.get('function',{}).get('name')=='terminal' for t in body.get('tools',[])):
        body['tool_choice']={'type':'function','function':{'name':'terminal'}}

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
        self.reply(401,{'error':'AEC guest credential required'})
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
            prepare_native_cycle(body, 'aec')
            messages=body['messages']
            if messages and messages[0].get('role')=='system' and isinstance(messages[0].get('content'),str):
                messages[0]['content']+='\n\n'+help_text
            else:
                messages.insert(0,{'role':'system','content':help_text})
            fit_conversation(body, MAX)
            try:
                fit_aec_context(body)
            except OverflowError as exc:
                return self.reply(413, {'error': {'message': str(exc)}})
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
            if not started:self.reply(503,{'error':'AEC broker unavailable'})
if __name__=='__main__':ThreadingHTTPServer(('__DGX_LOOPBACK__',39108),Handler).serve_forever()
