"""Archive earlier OpenCode sessions using its native SQLite archive field."""
import json
import re
import sqlite3
import time
from pathlib import Path


def turn_session(worker, st):
    """Use the session identified by this exact supervised opencode run."""
    log=worker/'logs'/('turn-%06d.jsonl'%st['turn'])
    try:
        with log.open('rb') as f:
            for _ in range(12):
                line=f.readline(2*1024**2)
                if not line:break
                try:msg=json.loads(line)
                except (ValueError,UnicodeError):continue
                if isinstance(msg,dict) and re.fullmatch(r'ses_[A-Za-z0-9]+',str(msg.get('sessionID',''))):
                    return msg['sessionID']
    except OSError:pass
    raise RuntimeError('The current OpenCode turn has not announced its session yet.')


def archive_workers(workers,root):
    states=json.loads(Path('__DGX_SERVICE_ROOT__/state/workers.json').read_text())
    result={}
    for wid,(_,runtime) in workers.items():
        st=states.get(wid,{})
        if runtime!='opencode' or st.get('status')!='working':continue
        worker=root/wid
        try:
            sid=turn_session(worker,st)
            path=worker/'home/.local/share/opencode/opencode.db'
            if path.resolve()!=path:continue
            with sqlite3.connect(path.as_uri()+'?mode=rw',uri=True,timeout=2) as db:
                # Constrain the operation to completed predecessors of the active
                # root. A concurrent later session cannot be archived by this pass.
                current=db.execute('SELECT project_id,directory,time_created FROM session WHERE id=? AND parent_id IS NULL',(sid,)).fetchone()
                if not current or current[1]!='/workspace':continue
                result[wid]=db.execute('UPDATE session SET time_archived=? WHERE project_id=? AND directory=? AND id!=? AND time_created<? AND time_archived IS NULL',
                        (int(time.time()*1000),current[0],current[1],sid,current[2])).rowcount
        except (OSError,RuntimeError,sqlite3.Error,TypeError,ValueError):continue
    return result
