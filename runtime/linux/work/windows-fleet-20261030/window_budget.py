"""A five-window budget for dedicated workload desktops; graceful closes only."""
import ctypes,ctypes.util,json,os,time,re
from pathlib import Path
LIMIT=5

def choose_closures(windows,limit=LIMIT):
    # The desktop's current work, foreground app and unsaved documents stay safe.
    protected={w['id'] for w in windows if w.get('protected') or w.get('dirty')}
    excess=max(0,len(windows)-limit)
    candidates=[w for w in windows if w['id'] not in protected]
    # Duplicate browsers/utilities go first; window order is oldest-first.
    candidates.sort(key=lambda w:(0 if w.get('duplicate') else 1,w.get('order',0)))
    return [w['id'] for w in candidates[:excess]]

class WindowsDesktop:
    def __init__(self):
        import ctypes.wintypes as w
        self.w=w;self.u=ctypes.WinDLL('user32',use_last_error=True);self.k=ctypes.WinDLL('kernel32',use_last_error=True)
        self.u.GetForegroundWindow.restype=w.HWND;self.u.GetShellWindow.restype=w.HWND
        self.u.GetWindowLongPtrW.restype=ctypes.c_ssize_t;self.u.GetWindowLongPtrW.argtypes=[w.HWND,ctypes.c_int]
        self.u.GetWindowTextW.argtypes=[w.HWND,w.LPWSTR,ctypes.c_int];self.u.GetClassNameW.argtypes=[w.HWND,w.LPWSTR,ctypes.c_int]
        self.u.IsWindowVisible.argtypes=[w.HWND];self.u.GetWindowThreadProcessId.argtypes=[w.HWND,ctypes.POINTER(w.DWORD)]
        self.u.PostMessageW.argtypes=[w.HWND,w.UINT,w.WPARAM,w.LPARAM]
        self.callback=ctypes.WINFUNCTYPE(w.BOOL,w.HWND,w.LPARAM)
    def windows(self):
        result=[];foreground=int(self.u.GetForegroundWindow() or 0);shell=int(self.u.GetShellWindow() or 0)
        def visit(hwnd,_):
            if not self.u.IsWindowVisible(hwnd) or int(hwnd)==shell:return True
            title=ctypes.create_unicode_buffer(1024);klass=ctypes.create_unicode_buffer(256);self.u.GetWindowTextW(hwnd,title,1024);self.u.GetClassNameW(hwnd,klass,256)
            if not title.value or klass.value in ('Progman','WorkerW','Shell_TrayWnd','Shell_SecondaryTrayWnd') or self.u.GetWindowLongPtrW(hwnd,-20)&0x80:return True
            dirty=bool(re.search(r'(^\*|unsaved|save changes|save your|do you want to save)',title.value,re.I))
            result.append({'id':int(hwnd),'protected':int(hwnd)==foreground or 'Live Work' in title.value or 'Swarm Worker' in title.value,'dirty':dirty,'duplicate':klass.value in ('Chrome_WidgetWin_1','CabinetWClass','ConsoleWindowClass'),'order':0})
            return True
        self.u.EnumWindows(self.callback(visit),0)
        for i,w in enumerate(reversed(result)):w['order']=i
        return result
    def close(self,ident):self.u.PostMessageW(ident,0x10,0,0) # WM_CLOSE: never terminate a process.

class LinuxDesktop:
    def __init__(self):
        self.x=ctypes.CDLL(ctypes.util.find_library('X11'));x=self.x
        x.XOpenDisplay.restype=ctypes.c_void_p;x.XOpenDisplay.argtypes=[ctypes.c_char_p];self.d=x.XOpenDisplay(None)
        if not self.d:raise RuntimeError('Workload display unavailable')
        x.XDefaultRootWindow.restype=ctypes.c_ulong;x.XDefaultRootWindow.argtypes=[ctypes.c_void_p];self.root=x.XDefaultRootWindow(self.d)
        x.XInternAtom.restype=ctypes.c_ulong;x.XInternAtom.argtypes=[ctypes.c_void_p,ctypes.c_char_p,ctypes.c_int]
        x.XGetWindowProperty.argtypes=[ctypes.c_void_p,ctypes.c_ulong,ctypes.c_ulong,ctypes.c_long,ctypes.c_long,ctypes.c_int,ctypes.c_ulong,ctypes.POINTER(ctypes.c_ulong),ctypes.POINTER(ctypes.c_int),ctypes.POINTER(ctypes.c_ulong),ctypes.POINTER(ctypes.c_ulong),ctypes.POINTER(ctypes.POINTER(ctypes.c_ubyte))]
        x.XFree.argtypes=[ctypes.c_void_p];x.XFlush.argtypes=[ctypes.c_void_p]
        self.error_callback=ctypes.CFUNCTYPE(ctypes.c_int,ctypes.c_void_p,ctypes.c_void_p)(lambda *_:0);x.XSetErrorHandler(self.error_callback)
    def atom(self,name):return self.x.XInternAtom(self.d,name.encode(),False)
    def prop(self,win,name):
        typ=ctypes.c_ulong();fmt=ctypes.c_int();n=ctypes.c_ulong();after=ctypes.c_ulong();data=ctypes.POINTER(ctypes.c_ubyte)()
        self.x.XGetWindowProperty(self.d,win,self.atom(name),0,16384,False,0,ctypes.byref(typ),ctypes.byref(fmt),ctypes.byref(n),ctypes.byref(after),ctypes.byref(data))
        if not data:return b''
        try:return list(ctypes.cast(data,ctypes.POINTER(ctypes.c_ulong))[:n.value]) if fmt.value==32 else ctypes.string_at(data,n.value)
        finally:self.x.XFree(data)
    def windows(self):
        active=self.prop(self.root,'_NET_ACTIVE_WINDOW');foreground=active[0] if active else 0;out=[]
        for i,ident in enumerate(self.prop(self.root,'_NET_CLIENT_LIST') or []):
            title=(self.prop(ident,'_NET_WM_NAME') or self.prop(ident,'WM_NAME') or b'').decode(errors='replace');klass=(self.prop(ident,'WM_CLASS') or b'').decode(errors='replace').lower()
            kind=self.prop(ident,'_NET_WM_WINDOW_TYPE');kind=kind if isinstance(kind,list) else []
            if not title or any(self.atom(k) in kind for k in ['_NET_WM_WINDOW_TYPE_DESKTOP','_NET_WM_WINDOW_TYPE_DOCK','_NET_WM_WINDOW_TYPE_TOOLTIP','_NET_WM_WINDOW_TYPE_NOTIFICATION']):continue
            dirty=bool(re.search(r'(^\*|unsaved|save changes|save your|do you want to save)',title,re.I))
            out.append({'id':ident,'order':i,'protected':ident==foreground or ('hermes' in title.lower() and ('workload' in klass or 'terminal' in klass)),'dirty':dirty,'duplicate':any(k in klass for k in ['chrom','firefox','webkit','code','thunar','terminal','matplotlib'])})
        return out
    def close(self,ident):
        class Data(ctypes.Union):_fields_=[('b',ctypes.c_char*20),('s',ctypes.c_short*10),('l',ctypes.c_long*5)]
        class Message(ctypes.Structure):_fields_=[('type',ctypes.c_int),('serial',ctypes.c_ulong),('send_event',ctypes.c_int),('display',ctypes.c_void_p),('window',ctypes.c_ulong),('message_type',ctypes.c_ulong),('format',ctypes.c_int),('data',Data)]
        class Event(ctypes.Union):_fields_=[('client',Message),('pad',ctypes.c_long*24)]
        e=Event();e.client.type=33;e.client.display=self.d;e.client.window=ident;e.client.message_type=self.atom('_NET_CLOSE_WINDOW');e.client.format=32;e.client.data.l[1]=2
        self.x.XSendEvent.argtypes=[ctypes.c_void_p,ctypes.c_ulong,ctypes.c_int,ctypes.c_long,ctypes.POINTER(Event)];self.x.XSendEvent(self.d,self.root,False,(1<<20)|(1<<19),ctypes.byref(e));self.x.XFlush(self.d)

def run(state,work):
    state=Path(state);work=Path(work);state.mkdir(exist_ok=True,parents=True);desktop=WindowsDesktop() if os.name=='nt' else LinuxDesktop();closed=0
    while True:
        try:
            takeover=(work/'HUMAN_CONTROL').exists()
            if os.name=='nt':
                try:c=json.loads((state/'control.json').read_text(encoding='utf-8-sig'));takeover=bool(c.get('human_control')) or time.time()-c.get('updated_at',0)>45
                except Exception:takeover=True
            try:opening=json.loads((state/'viewer-opening.json').read_text(encoding='utf-8-sig')).get('until',0)>time.time()
            except Exception:opening=False
            wins=desktop.windows();takeover=takeover or opening;closing=[] if takeover else choose_closures(wins)
            for ident in closing:desktop.close(ident);closed+=1
            data={'at':time.time(),'limit':LIMIT,'open_windows':len(wins),'close_requests':closed,'human_control':takeover,'excess_protected':max(0,len(wins)-len(closing)-LIMIT)}
            p=state/'window-policy.json';tmp=p.with_suffix('.pending');tmp.write_text(json.dumps(data));tmp.replace(p)
        except Exception as e:
            (state/'window-policy-error.json').write_text(json.dumps({'at':time.time(),'error':type(e).__name__}))
        time.sleep(1)
if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('--state',required=True);p.add_argument('--work',required=True);a=p.parse_args();run(a.state,a.work)
