"""Request training on the station from the assigned robotics sandbox."""
import argparse
import json
import socket
from pathlib import Path

parser = argparse.ArgumentParser(description=__doc__)
commands = parser.add_subparsers(dest="action", required=True)
commands.add_parser("status")
commands.add_parser("evaluate")
start = commands.add_parser("start")
start.add_argument("--envs", type=int, choices=(32, 64, 128), default=64)
start.add_argument("--iterations", type=int, default=100)
start.add_argument("--seed", type=int, default=43)
start.add_argument("--fresh", action="store_true", help="Start from new weights")
args = parser.parse_args()
with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
    client.settimeout(15)
    client.connect(str(Path(__file__).with_name("microduck.sock")))
    client.sendall(json.dumps(vars(args)).encode() + b"\n")
    result = json.loads(client.makefile("rb").readline(32768))
print(json.dumps(result, indent=2))
raise SystemExit(int("error" in result))
