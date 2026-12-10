"""Submit the worker's own FreeCAD Python to its interactive desktop and print its receipt."""
import json
import os
from pathlib import Path
import sys
import time
import uuid

def main():
    if len(sys.argv) > 2:
        raise SystemExit('Usage: cad-call.cmd [script.py] (or supply Python on stdin)')
    code = Path(sys.argv[1]).read_bytes() if len(sys.argv) == 2 else sys.stdin.buffer.read()
    if not code.strip() or len(code) > 512 * 1024:
        raise SystemExit('Expected a nonempty CAD command under 512 KiB')
    compile(code, '<worker-cad-command>', 'exec')
    root = Path(os.environ['LOCALAPPDATA']) / 'AEC' / 'cad-console'
    inbox = root / 'inbox'
    stem = 'worker-' + uuid.uuid4().hex
    temp = inbox / (stem + '.tmp')
    temp.write_bytes(code)
    temp.replace(inbox / (stem + '.py'))
    result = root / 'receipts' / (stem + '.json')
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        if result.is_file():
            data = json.loads(result.read_text(encoding='utf-8'))
            print(json.dumps(data, ensure_ascii=True))
            return 0 if data['ok'] else 1
        time.sleep(.2)
    raise SystemExit(f'Command is pending. Inspect {result} before retrying.')

if __name__ == '__main__':
    sys.exit(main())
