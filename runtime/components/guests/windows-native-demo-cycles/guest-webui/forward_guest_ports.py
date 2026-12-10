"""Keep QEMU's live loopback forwards for the six existing Windows guests, including after reboots."""
import json
from pathlib import Path
import socket
import time

def ensure_forward(n):
    path = Path.home() / "work/windows-vms-20261030" / f"win-{n:02}" / "qmp.sock"
    port = 44300+n
    with socket.socket(socket.AF_UNIX) as client:
        client.settimeout(3)
        client.connect(str(path))
        with client.makefile("rwb", buffering=0) as qmp:
            qmp.readline()

            def cmd(name, args):
                qmp.write(json.dumps({"execute": name, "arguments":args}).encode()+b"\n")
                while True:
                    data = json.loads(qmp.readline())
                    if "return" in data: return data["return"]
                    if "error" in data: raise RuntimeError(str(data["error"]))

            cmd("qmp_capabilities", {})
            status = cmd("human-monitor-command", {"command-line":"info usernet"})
            if any("HOST_FORWARD" in line and "__DGX_LOOPBACK__" in line and str(port) in line.split() and "19119" in line.split() for line in status.splitlines()):
                return
            result = cmd("human-monitor-command", {"command-line":f"hostfwd_add net0 tcp:__DGX_LOOPBACK__:{port}-:19119"})
            if result.strip():
                raise RuntimeError(result)

if __name__ == "__main__":
    while True:
        for i in range(1,7):
            try: ensure_forward(i)
            except (ValueError, OSError, RuntimeError) as error: print(i, type(error).__name__, flush=True)
        time.sleep(15)
