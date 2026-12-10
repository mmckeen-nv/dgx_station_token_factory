"""Persistent completed usage; GPU-only measured energy. No fabricated host power."""
import json,sqlite3,time,threading,subprocess,csv,io,datetime
from pathlib import Path
from incremental_events import files, read_new
R=Path('__DGX_SERVICE_ROOT__');lock=threading.Lock();last_scan=0;cached_gpu={};last_gpu=0

def iso(t):return datetime.datetime.fromtimestamp(t,datetime.timezone.utc).isoformat()
def usage():
 global last_scan
 with lock:
  db=sqlite3.connect(R/'state/usage.sqlite')
  db.execute('CREATE TABLE IF NOT EXISTS calls(id TEXT PRIMARY KEY, at REAL, input INTEGER, output INTEGER)')
  if time.monotonic()-last_scan>2:
   db.execute('CREATE TABLE IF NOT EXISTS event_offsets(file_key TEXT PRIMARY KEY, position INTEGER NOT NULL)')
   offsets=dict(db.execute('SELECT file_key,position FROM event_offsets'))
   def count(event):
    if event.get('kind')=='complete' and event.get('request_id') and isinstance(event.get('at'),(int,float)):
     db.execute('INSERT OR IGNORE INTO calls VALUES(?,?,?,?)',(event['request_id'],event['at'],event.get('prompt_tokens',0),event.get('completion_tokens',0)))
   with db:
    positions=read_new(files(R/'state'),offsets,count)
    db.execute('DELETE FROM event_offsets')
    db.executemany('INSERT INTO event_offsets VALUES(?,?)',positions.items())
   db.commit();last_scan=time.monotonic()
  try:since=json.loads((R/'state/cost-period.json').read_text())['at']/1000
  except (OSError,ValueError,KeyError):since=0
  first,i,o,n=db.execute('SELECT MIN(at),COALESCE(SUM(input),0),COALESCE(SUM(output),0),COUNT(*) FROM calls WHERE at>=?',(since,)).fetchone();db.close()
  return {'totalInputTokens':i,'totalDecodeTokens':o,'requests':n,'costResetAt':iso(since) if since else None,'usageStartedAt':iso(first) if first else None}
def hardware():
 global last_gpu,cached_gpu
 with lock:
  if time.monotonic()-last_gpu<5:return cached_gpu
  last_gpu=time.monotonic();now=time.time()
  try:
   raw=subprocess.check_output(['/usr/lib/wsl/lib/nvidia-smi','--query-gpu=uuid,name,power.draw,memory.used,memory.total,utilization.gpu,temperature.gpu','--format=csv,noheader,nounits'],text=True,timeout=3)
   def val(x):
    try:return float(x)
    except ValueError:return None
   gpus=[]
   for r in csv.reader(io.StringIO(raw)):
    gpus.append(dict(zip(('uuid','name','powerWatts','memoryUsedMiB','memoryTotalMiB','utilizationPercent','temperatureC'),[r[0].strip(),r[1].strip(),*[val(x) for x in r[2:]]])))
   watts=sum(g['powerWatts'] for g in gpus if g['powerWatts'] is not None)
   p=R/'state/gpu-energy.json'
   try:s=json.loads(p.read_text())
   except (OSError,ValueError):s={'startedAt':now,'kWh':0}
   dt=now-s.get('at',now)
   if 0<dt<30:s['kWh']+=(s.get('watts',watts)+watts)/2*dt/3600000
   s.update(at=now,watts=watts);p.write_text(json.dumps(s))
   cached_gpu={'state':'ready','sampledAt':iso(now),'gpus':gpus,'powerWatts':watts,'energyKWh':s['kWh'],'startedAt':iso(s['startedAt']),'scope':'GPU boards only; CPU, RAM and system power excluded'}
  except Exception:cached_gpu={**cached_gpu,'state':'unavailable'}
  return cached_gpu
