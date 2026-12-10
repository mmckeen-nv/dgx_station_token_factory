"""Bounded classifier totals shared by Linux routing processes. No request content is stored."""
import logging
from pathlib import Path
import sqlite3
import time

DATABASE = Path(__file__).with_name('classifier-metrics.sqlite3')
BOUNDS = (.01, .025, .05, .1, .25, .5, .75, 1, 1.5, 2, 3, 4, 5, 6, 8, 12, 20)
SCHEMA = """CREATE TABLE IF NOT EXISTS classifier (
    outcome TEXT, bin INTEGER, n INTEGER, elapsed REAL, input INTEGER, output INTEGER,
    missing INTEGER, PRIMARY KEY(outcome, bin))"""
UPSERT = """INSERT INTO classifier VALUES(?,?,1,?,?,?,?)
    ON CONFLICT(outcome, bin) DO UPDATE SET
    n=n+1, elapsed=elapsed+excluded.elapsed, input=input+excluded.input,
    output=output+excluded.output, missing=missing+excluded.missing"""
last_warning = 0.


def initialize():
    with sqlite3.connect(DATABASE) as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.execute(SCHEMA)


def record(outcome, elapsed=0., usage=None):
    global last_warning
    usage = usage if isinstance(usage, dict) else {}
    def token_count(key):
        value = usage.get(key)
        return value if type(value) is int and value >= 0 else None
    prompt, completion = token_count('prompt_tokens'), token_count('completion_tokens')
    missing = outcome not in ('cached', 'busy') and (prompt is None or completion is None)
    bucket = next((i for i, bound in enumerate(BOUNDS) if elapsed <= bound), len(BOUNDS))
    try:
        db = sqlite3.connect(DATABASE, timeout=.05)
        try:
            with db:
                db.execute(UPSERT, (outcome, bucket, elapsed, prompt or 0, completion or 0, int(missing)))
        finally:
            db.close()
    except sqlite3.Error:
        if time.monotonic() - last_warning > 60:
            last_warning = time.monotonic()
            logging.getLogger(__name__).exception('Could not record classifier telemetry')


if __name__ == '__main__':
    initialize()
