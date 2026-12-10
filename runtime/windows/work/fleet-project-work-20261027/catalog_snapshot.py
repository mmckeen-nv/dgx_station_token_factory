"""Build the public output index once per interval on a WAL reader."""
from contextlib import closing
import copy
import logging
import sqlite3
import threading
import time


class OutputIndex:
    def __init__(self, catalog, interval=10):
        self.catalog = catalog
        self.interval = interval
        self.latest = None
        self.error = None

    def refresh(self):
        reader = copy.copy(self.catalog)
        uri = (reader.store / 'catalog.sqlite').resolve().as_uri() + '?mode=ro'
        with closing(sqlite3.connect(uri, uri=True, timeout=2)) as db:
            reader.db = db
            try:
                db.execute('BEGIN')
                result = reader.output_status()
            finally:
                db.rollback()
        self.latest = (time.monotonic(), result)
        self.error = None

    def run(self):
        while True:
            try:
                self.refresh()
            except Exception as exc:
                message = f'{type(exc).__name__}: {exc}'
                if self.error != message:
                    logging.warning('Could not refresh output index: %s', message)
                self.error = message
            time.sleep(self.interval)

    def start(self):
        threading.Thread(target=self.run, name='output-index', daemon=True).start()

    def get(self):
        latest = self.latest
        if latest and time.monotonic() - latest[0] < 60:
            import current_publication
            response=latest[1]
            entries=response.get('agents',[])
            changed={}
            for row in entries:
                worker=row['id']
                floor=current_publication.started_ns(worker)
                if floor and abs(floor/1e9-(row.get('run_started_at') or 0))>0.001:
                    changed[worker]={'id':worker,'current_task':current_publication.JOB,'file_count':0,'total_file_count':0,'preview':None,'run_started_at':floor/1e9,'publication_state':'waiting-current-run'}
            if changed:
                return {**response,'agents':[changed.get(row['id'],row) for row in entries]}
            return response
        return None


class AcceptedTasks:
    """Track verified tasks as complete events arrive, including after log rotation."""
    def __init__(self):
        self.identity = None
        self.offset = 0
        self.tasks = set()

    def read(self, path):
        import json
        import os
        with path.open('rb') as events:
            stat = os.fstat(events.fileno())
            identity = (stat.st_dev, stat.st_ino)
            if self.identity != identity or self.offset > stat.st_size:
                self.identity, self.offset = identity, 0
                self.tasks.clear()
            events.seek(self.offset)
            while events.tell() < stat.st_size:
                line = events.readline()
                if not line.endswith(b'\n'):
                    break
                self.offset = events.tell()
                try:
                    event = json.loads(line)
                    if event.get('kind') == 'case-accepted':
                        self.tasks.add((event['worker'], event['task']))
                except (ValueError, KeyError, AttributeError):
                    continue
        return self.tasks
