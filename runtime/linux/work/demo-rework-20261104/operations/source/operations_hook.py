"""Operator-owned, read-only live evidence adapter for the factory desktop."""
import sys,time,threading
from pathlib import Path
_lock=threading.Lock();_last=0

def refresh(work):
 global _last
 work=Path(work)
 if work.name!='windows-01' or time.monotonic()-_last<25 or not _lock.acquire(False):return
 try:
  _last=time.monotonic()
  source=work/'presentation-tools-v4/operations-studio'
  sys.path.insert(0,str(source)) if str(source) not in sys.path else None
  from publish_operations import publish,manifest
  job=work/'deliverables/job-000000'
  publish(job.parent,'windows-01',job/'operations-studio');manifest(job,'windows-01')
 except Exception as exc:
  # Do not interrupt the desktop or agent because an artifact is being saved.
  (work/'operations-viewer-error.txt').write_text(str(exc)[:500])
 finally:_lock.release()
