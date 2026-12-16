"""Publish CFD guest process state and file-backed views using the guest's private Station route."""
import ctypes
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

KIT = Path('C:/CFD')
PROJECT = Path.home() / 'Documents/CFD'
ENDPOINT = 'http://__DGX_CFD_GATEWAY__:39118/v1/lab-observation'
QUERY = """$p=Get-CimInstance Win32_Process -Filter "Name='Hermes Agent.exe' OR Name='SU2_CFD.exe' OR Name='paraview.exe'"
ConvertTo-Json -Compress -InputObject @($p|Select-Object Name,ProcessId,SessionId,CommandLine)"""


def running_apps():
    output = subprocess.check_output(
        ['powershell.exe','-NoProfile','-NonInteractive','-Command',QUERY],
        text=True, timeout=15, creationflags=subprocess.CREATE_NO_WINDOW)
    rows = [p for p in json.loads(output) if p['SessionId'] > 0]
    views = [p for p in rows if p['Name'].lower() == 'paraview.exe']
    counts = [0]
    for view in views:
        match = re.search(r'(?:^|\s)--state(?:=|\s+)(?:"([^"]+\.pvsm)"|(\S+\.pvsm))(?=\s|$)' , view.get('CommandLine') or '', re.I)
        if not match:
            continue
        state = Path(match[1] or match[2]).resolve()
        if state.parent != (PROJECT/'presentation').resolve() or not state.is_file():
            continue
        try:
            fields = json.loads(state.with_suffix('.json').read_text())['fields']
            if 1 <= len(fields) <= 2 and all(Path(f['file']).is_file() for f in fields):
                counts.append(len(fields))
        except (OSError, ValueError, KeyError):
            pass
    return {'desktop':any(p['Name'].lower() == 'hermes agent.exe' for p in rows),
            'solving':any(p['Name'].lower() == 'su2_cfd.exe' for p in rows),
            'paraview':bool(views), 'fieldCount':max(counts)}


def main():
    if os.environ['COMPUTERNAME'].casefold() != '__DGX_CFD_COMPUTER__'.casefold() or os.environ['USERNAME'].lower() != '__DGX_CFD_USER__'.lower():
        raise SystemExit('Expected the standard CFD guest user')
    kernel = ctypes.windll.kernel32
    kernel.CreateMutexW.restype = ctypes.c_void_p
    handle = kernel.CreateMutexW(None, False, 'Local\\TokenFactoryCfdObservation')
    if not handle or kernel.GetLastError() == 183:
        return
    token = Path('C:/ProgramData/CFD-Worker/guest-token').read_text().strip()
    # Optional commissioning evidence readers are installed by the operator in the read-only kit.
    reads = {'native':'cfd-native-query.py','engineering':'cfd-dataset-verify.py','authorship':'cfd-verify-native-source.py'}
    last = {}
    deadline = time.monotonic() + 7200 if '--verify' in sys.argv else 0
    tick = 0
    while True:
        try:
            if time.monotonic() < deadline:
                for key, name in reads.items():
                    if key != 'native' and tick % 3: continue
                    if not (KIT/name).is_file(): continue
                    p = subprocess.run([sys.executable,str(KIT/name)], capture_output=True,
                                       text=True, timeout=30, creationflags=subprocess.CREATE_NO_WINDOW)
                    if p.returncode == 0:
                        last[key] = json.loads(p.stdout)
            else:
                last.clear()
            body = json.dumps({'worker':'cfd-01','apps':running_apps(),**last}).encode()
            req = urllib.request.Request(ENDPOINT, data=body, headers={
                'Authorization':'Bearer '+token,'Content-Type':'application/json'})
            with urllib.request.urlopen(req,timeout=8) as reply:
                reply.read()
        except (OSError, ValueError, KeyError, subprocess.SubprocessError):
            pass
        tick += 1
        time.sleep(14)


if __name__ == '__main__':
    main()
