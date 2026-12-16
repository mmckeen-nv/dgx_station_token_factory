"""Resolve an asynchronously launched native Hermes terminal receipt."""
import json
from pathlib import Path
import re
import shlex


def background_receipt(db, home, run, started_at):
    rows=db.execute("""SELECT id,session_id,tool_call_id,content FROM messages
        WHERE role='tool' AND timestamp BETWEEN ? AND ? AND instr(content,'Background process started')>0
        ORDER BY id LIMIT 128""",(started_at-20,started_at+90))
    for result_id,session,call_id,raw in rows:
        try:
            launch=json.loads(raw)
            handle=launch['session_id']
            if not re.fullmatch(r'proc_[a-f0-9]{12,32}',handle) or launch.get('exit_code')!=0:continue
            path=Path(home)/'logs/process-results'/(handle+'.json')
            if path.resolve()!=path or path.stat().st_size>2*1024**2:continue
            record=json.loads(path.read_bytes())
            if (record.get('id')!=handle or record.get('parent_session_id')!=session
                    or int(record['exit_code'])!=0 or record.get('completion_reason')!='exited'
                    or abs(float(record['started_at'])-started_at)>15):
                continue
            request=db.execute("""SELECT id,tool_calls FROM messages WHERE role='assistant'
                AND session_id=? AND id<? AND instr(tool_calls,?)>0 ORDER BY id DESC LIMIT 1""",
                (session,result_id,call_id)).fetchone()
            if not request:continue
            call=next(c for c in json.loads(request[1]) if c.get('id')==call_id)
            args=json.loads(call['function']['arguments'])
            if call['function']['name']!='terminal' or args.get('background') is not True or args.get('command')!=record.get('command'):continue
            argv=shlex.split(args['command'])
            if not any(x.endswith('/pulse.py') and argv[i+1:i+2]==['run'] for i,x in enumerate(argv)):continue
            for line in record['output'].splitlines():
                if not line.startswith('{'):continue
                try:receipt=json.loads(line)
                except ValueError:continue
                if receipt.get('started')==run['pair_id']:
                    return {'session':session,'request_message':request[0],'result_message':result_id,
                            'background_handle':handle,'turn':run['turn']}
        except (KeyError,TypeError,ValueError,StopIteration,OSError):
            continue
    return None
