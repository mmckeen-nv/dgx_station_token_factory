"""Best-effort local visualization events; never carry prompt or response content."""
import json,socket,time,uuid

class StreamEvents:
    def __init__(self,worker):
        self.worker=worker
        self.request_id=uuid.uuid4().hex
        self.sequence=0
        self.model=None
        self.request_kind="request"
        self.last={}
        self.calls={}
        self.counted_calls=set()
        self.socket=None
        try:
            self.socket=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
            self.socket.setblocking(False)
        except OSError:pass
    def emit(self,kind):
        if self.socket is None or self.model is None:return
        now=time.monotonic()
        # Leading-edge sampling only: no timers, deferred batches or replays.
        if kind in ('output','reasoning','tool') and now-self.last.get(kind,-1e10)<.1:return
        self.last[kind]=now;self.sequence+=1
        event={'id':self.request_id+':'+str(self.sequence),'worker':self.worker,'kind':kind,'at':time.time_ns()//1000000,'model':self.model}
        try:self.socket.sendto(json.dumps(event,separators=(',',':')).encode(),('__DGX_LOOPBACK__',3112))
        except OSError:pass
    def received(self,data):
        messages=data.get('messages') or []
        self.request_kind='result' if messages and messages[-1].get('role')=='tool' else 'request'
    def selected(self,model):
        if model not in ('beam','flint','glm','kimi','deepseek','nemotron','glm_flash'):return
        if self.model is not None:self.emit('complete')
        self.model=model;self.last={};self.calls={};self.counted_calls=set()
        self.emit(self.request_kind)
    def delivered(self,obj):
        for choice in obj.get('choices') or []:
            delta=choice.get('delta') or choice.get('message') or {}
            if delta.get('reasoning_content') or delta.get('reasoning'):self.emit('reasoning')
            if delta.get('content'):self.emit('output')
            # Tool argument deltas are fragments, not additional tool calls.
            # Count distinct calls only when the completed choice is delivered.
            choice_index=choice.get('index',0)
            for position,call in enumerate(delta.get('tool_calls') or []):
                key=(choice_index,call.get('index',position))
                record=self.calls.setdefault(key,{'id':'','name':''})
                if call.get('id'):record['id']=call['id']
                record['name']+=call.get('function',{}).get('name') or ''
            if choice.get('finish_reason') in ('tool_calls','stop'):
                for key,record in self.calls.items():
                    if key[0]==choice_index and record['id'] and record['name'] and key not in self.counted_calls:
                        self.counted_calls.add(key);self.emit('tool_call')
            if any(call.get('function',{}).get('name') or call.get('function',{}).get('arguments') for call in delta.get('tool_calls') or []):self.emit('tool')
    def close(self):
        if self.socket is not None:
            self.emit('complete')
            self.socket.close()
            self.socket=None
