#!/usr/bin/env python3
"""Watch only this instrument's child; preserve the native worker and cgroup limits."""
import os, signal, subprocess, sys, time
from pathlib import Path

def rss_bytes(pid):
 try:
  for line in Path(f'/proc/{pid}/status').read_text().splitlines():
   if line.startswith('VmRSS:'):return int(line.split()[1])*1024
 except (FileNotFoundError,ProcessLookupError):pass
 return 0

def main():
 if len(sys.argv)<2:raise SystemExit('Usage: bounded_cpu.py PROGRAM [ARGS...]')
 child=subprocess.Popen(sys.argv[1:],start_new_session=True);begin=time.monotonic();peak=0;reason=None
 try:
  def stop(signum,frame):raise SystemExit(128+signum)
  for signum in [signal.SIGTERM,signal.SIGINT,signal.SIGHUP]:signal.signal(signum,stop)
  while child.poll() is None:
   rss=rss_bytes(child.pid);peak=max(peak,rss)
   if rss>2300*1024**2:reason='CPU instrument exceeded its 2300MiB RSS allowance; reduce receiver batch size, launch samples or candidate-path cap, then record convergence across bounded runs.'
   if time.monotonic()-begin>900:reason='CPU instrument exceeded 900 seconds; choose a smaller bounded run and retain its timing evidence.'
   if reason:break
   time.sleep(.02)
  if reason:
   os.killpg(child.pid,signal.SIGTERM)
   try:child.wait(timeout=3)
   except subprocess.TimeoutExpired:os.killpg(child.pid,signal.SIGKILL);child.wait()
   print(reason,file=sys.stderr);return 75
  return child.wait()
 except BaseException:
  if child.poll() is None:
   os.killpg(child.pid,signal.SIGTERM)
   try:child.wait(timeout=3)
   except subprocess.TimeoutExpired:os.killpg(child.pid,signal.SIGKILL);child.wait()
  raise
 finally:
  print(f'CPU instrument: peak observed RSS={peak/1024**2:.1f}MiB, wall={time.monotonic()-begin:.3f}s',file=sys.stderr)
if __name__=='__main__':raise SystemExit(main())
