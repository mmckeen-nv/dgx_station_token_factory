import json, http.server, socketserver, threading, os
import workshop, storage

class Handler(http.server.BaseHTTPRequestHandler):
    def _send(self, code, obj):
        data = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/health":
            self._send(200, {"status": "ok"})
        elif self.path == "/orders":
            st = self.server.store
            rows = st.conn.execute("SELECT data,version FROM orders").fetchall()
            out = []
            for d,v in rows:
                o = json.loads(d); o["version"]=v; out.append(o)
            self._send(200, out)
        elif self.path == "/":
            html = """<!DOCTYPE html><html><body>
<h1>Workshop Orders</h1>
<label>Filter status: <select id='f'><option value=''>all</option>
<option>new</option><option>assigned</option><option>in_progress</option><option>done</option><option>canceled</option>
</select></label>
<table id='t'><thead><tr><th>id</th><th>title</th><th>equipment</th><th>priority</th><th>status</th></tr></thead><tbody></tbody></table>
<script>
async function load(){const r=await fetch('/orders');const d=await r.json();const f=document.getElementById('f').value;
const tb=document.querySelector('#t tbody');tb.innerHTML='';
d.filter(o=>!f||o.status===f).forEach(o=>{const tr=document.createElement('tr');
tr.innerHTML='<td>'+o.id+'</td><td>'+o.title+'</td><td>'+o.equipment+'</td><td>'+o.priority+'</td><td>'+o.status+'</td>';tb.appendChild(tr);});
}
document.getElementById('f').addEventListener('change',load);load();
</script></body></html>"""
            data = html.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self):
        if self.path == "/orders":
            try:
                n = int(self.headers.get("Content-Length", 0))
                raw = self.rfile.read(n)
                rec = json.loads(raw)
            except Exception:
                self._send(400, {"error": "bad json"})
                return
            try:
                v = workshop.validate_order(rec)
            except ValueError as e:
                self._send(400, {"error": str(e)})
                return
            try:
                self.server.store.create(v)
            except ValueError as e:
                self._send(409, {"error": str(e)})
                return
            self._send(201, v)
        else:
            self._send(404, {"error": "not found"})

    def log_message(self, *a):
        pass

class ThreadingHTTPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True

def make_server(host, port, db_path):
    srv = ThreadingHTTPServer((host, port), Handler)
    srv.store = storage.Store(db_path)
    return srv
