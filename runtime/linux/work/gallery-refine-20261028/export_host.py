"""Read-only export of independent guests. A slow VM cannot serialize the other exports."""
import zlib
import concurrent.futures,io,json,subprocess,sys,tarfile,tempfile
from pathlib import Path
r=Path('__DGX_LINUX_HOME__/work/ubuntu-vms-20261028');src=Path(__file__).with_name('export_guest.py').read_text();
# The local publisher owns this pipe. Keep the bounded wire protocol for the
# forced-command SSH exporter on the second station.
if sys.argv[1:]==['--local-inventory']:
 seen=json.load(sys.stdin)
else:
 raw=sys.stdin.buffer.read(4*1024*1024+1)
 if len(raw)>4*1024*1024:raise ValueError('Inventory too large')
 if raw.startswith(b'ZINV1\n'):
  decoder=zlib.decompressobj()
  raw=decoder.decompress(raw[6:],64*1024*1024+1)
  if len(raw)>64*1024*1024 or not decoder.eof or decoder.unused_data:
   raise ValueError('Invalid compressed inventory')
 seen=json.loads(raw or b'{}')
errors={}
def collect(v):
 c=json.loads((v/'config.json').read_text());ident=c['id'];state=seen.get(ident,{})
 code='import io,sys\nsys.stdin=io.StringIO('+repr(json.dumps(state))+')\n'+src
 cmd=['ssh','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=8','-o','ServerAliveInterval=10','-o','ServerAliveCountMax=2','-o','UserKnownHostsFile='+str(r/'known_hosts'),'-i',str(r/'vm_ed25519'),'-p',str(c['ssh_port']),'__DGX_GUEST_USER_AT____DGX_LOOPBACK__','python3 -']
 f=tempfile.TemporaryFile()
 try:
  run=subprocess.run(cmd,input=code.encode(),stdout=f,stderr=subprocess.PIPE,timeout=90)
  if run.returncode:raise RuntimeError('Guest evidence export unavailable')
  size=f.tell();f.seek(0);return ident,f,size
 except Exception:f.close();raise
with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool,tarfile.open(fileobj=sys.stdout.buffer,mode='w|') as archive:
 futures={pool.submit(collect,v):v.name[-2:] for v in sorted(r.glob('vm-0[1-6]'))}
 for future in concurrent.futures.as_completed(futures):
  ident=futures[future]
  try:
   ident,f,size=future.result()
   with f:info=tarfile.TarInfo(ident+'.tar');info.size=size;archive.addfile(info,f)
  except Exception as e:errors[ident]='Guest export timed out' if isinstance(e,subprocess.TimeoutExpired) else 'Guest evidence export unavailable'
 data=json.dumps({'errors':errors}).encode();info=tarfile.TarInfo('host.json');info.size=len(data);archive.addfile(info,io.BytesIO(data))
