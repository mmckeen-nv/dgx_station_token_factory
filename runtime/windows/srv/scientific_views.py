"""Presentation-only adapters for the current worker data and native analysis."""
import functools
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import subprocess

NODE='__DGX_OPT_ROOT__/node-v24.11.1-linux-arm64/bin/node'

def parses(source):
    return subprocess.run([NODE,'--input-type=module','--check'],input=source,
        stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=5).returncode==0

@functools.lru_cache(maxsize=4)
def space_script(raw):
    # Keep the native module whenever possible. Broken concatenated prose in
    # the detail formatter must not disable the mission and propagation views.
    if len(raw)>2*1024**2 or parses(raw):return raw
    start=raw.find(b'function detail(r){')
    end=raw.find(b'\nasync function choose(id)',start)
    if start<0 or end<0 or b"$('plan').textContent+=" not in raw[start:end]:return raw
    detail=Path(__file__).with_name('space_detail.js').read_bytes()
    candidate=raw[:start]+detail+raw[end:]
    return candidate if parses(candidate) else raw

def fusion_analysis(station,root,pair):
    db=station/'outputs/catalog/catalog.sqlite'
    try:
        with sqlite3.connect(db.as_uri()+'?mode=ro',uri=True,timeout=1) as conn:
            row=conn.execute("""SELECT c.path,a.id,a.mtime_ns FROM current_artifacts c
                JOIN artifacts a ON a.id=c.id WHERE c.worker='ubuntu-05' AND c.task='job-900001'
                AND c.path GLOB 'observations-t[0-9]*.md' ORDER BY a.mtime_ns DESC LIMIT 1""").fetchone()
        if not row or not (root/row[0]).is_file():return None
        # Only render the reference comparison if this analysis turn explicitly
        # documents the binding to that published pair in its maintenance log.
        turn=re.fullmatch(r'observations-t(\d+)[a-zA-Z0-9_-]*\.md',row[0]).group(1)
        maint=root/('maintenance-t'+turn+'.md')
        attached=bool(pair and maint.is_file() and maint.stat().st_size<128*1024 and pair in maint.read_text())
        return {'turn':int(turn),'url':'/api/preview/'+row[1],'reference_bound':attached}
    except (OSError,ValueError,TypeError,AttributeError,sqlite3.Error):return None
