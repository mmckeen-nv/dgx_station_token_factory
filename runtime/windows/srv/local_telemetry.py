"""Bounded local inference receipts. No prompts, responses, or credentials."""
import json,time,threading,uuid
from pathlib import Path
R=Path(__file__).resolve().parent;PATH=R/'state/inference-events.jsonl';LOCK=threading.Lock()
def record(kind,**fields):
 row={'id':uuid.uuid4().hex,'at':time.time(),'kind':kind,**fields}
 with LOCK:
  if PATH.exists() and PATH.stat().st_size>8*1024**2:PATH.replace(PATH.with_suffix('.previous.jsonl'))
  with PATH.open('a',encoding='utf-8') as f:f.write(json.dumps(row)+'\n')
 return row
from incremental_events import RecentEvents
_recent = RecentEvents(PATH.parent)

def events():
 return _recent.read()
