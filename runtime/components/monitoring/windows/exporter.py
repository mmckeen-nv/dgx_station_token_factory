import ctypes
import shutil
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
class Memory(ctypes.Structure):
    _fields_=[('dwLength',ctypes.c_ulong),('dwMemoryLoad',ctypes.c_ulong)]+[(key,ctypes.c_ulonglong) for key in ('totalPhys','availPhys','totalPage','availPage','totalVirtual','availVirtual','availExtended')]
class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def do_GET(self):
        if self.path!='/metrics':
            self.send_error(404);return
        memory=Memory()
        memory.dwLength=ctypes.sizeof(memory)
        rows=[]
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(memory)):
            rows.append(f'station_windows_available_memory_bytes {memory.availPhys}')
        root=Path(__file__).resolve().parent
        rows.append(f'station_windows_free_disk_bytes {shutil.disk_usage(root).free}')
        good=False
        try:
            data=(root/'spool'/'sample.prom').read_text()
            stamp=float(data.splitlines()[-1].split()[1])
            good=0<=time.time()-stamp<75
            if good:rows.append(data.rstrip())
        except (OSError,ValueError,IndexError):pass
        rows.append(f'station_wsl_telemetry_fresh {int(good)}')
        raw=('\n'.join(rows)+'\n').encode()
        self.send_response(200);self.send_header('Content-Type','text/plain; version=0.0.4');self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)
if __name__=='__main__':ThreadingHTTPServer(('__DGX_LOOPBACK__',39092),Handler).serve_forever()
