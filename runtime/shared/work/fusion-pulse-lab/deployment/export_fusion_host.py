"""Narrow branch of Station 2's existing forced read-only command."""
import re
import resource
import subprocess
import sys
import tempfile
from pathlib import Path

def serve(request):
    if set(request)!={'kind','if_sha256'} or request['kind']!='fusion-page/v1':
        raise ValueError("Unexpected export request")
    known=request['if_sha256']
    if not isinstance(known,str) or not re.fullmatch('(?:[0-9a-f]{64}|)',known):
        raise ValueError("Invalid conditional digest")
    base=Path.home()/'work/ubuntu-vms-20261028'
    if any((base/flag).exists() for flag in ('STOP','DRAIN')):
        print('{"status":"held"}')
        return
    source=Path(__file__).with_name('export_fusion_guest.py').read_bytes()
    # Fixed hostname, user, port, read-only operation; no path supplied by caller.
    cmd=['ssh','-T','-o','BatchMode=yes','-o','IdentitiesOnly=yes','-o','StrictHostKeyChecking=yes',
         '-o','ConnectTimeout=4','-o','UserKnownHostsFile='+str(base/'known_hosts'),'-i',str(base/'vm_ed25519'),
         '-p','10026','__DGX_GUEST_USER_AT____DGX_LOOPBACK__',"python3 - '"+known+"'"]
    with tempfile.TemporaryFile() as out:
        cap=8*1024**2+2048
        subprocess.run(cmd,input=source,stdout=out,stderr=subprocess.DEVNULL,check=True,timeout=10,
                       preexec_fn=lambda:resource.setrlimit(resource.RLIMIT_FSIZE,(cap,cap)))
        out.seek(0)
        sys.stdout.buffer.write(out.read(cap))
