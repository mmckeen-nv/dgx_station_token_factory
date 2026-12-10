import sqlite3, json, math, threading

class Store:
    def __init__(self, path):
        self.path = path
        self.conn = sqlite3.connect(path, timeout=30, check_same_thread=False, isolation_level=None)
        self.conn.execute("PRAGMA busy_timeout=30000")
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.lock = threading.RLock()
        self.conn.execute("CREATE TABLE IF NOT EXISTS orders (id TEXT PRIMARY KEY, data TEXT NOT NULL, version INTEGER NOT NULL)")
        self.conn.execute("CREATE TABLE IF NOT EXISTS reservations (id INTEGER PRIMARY KEY AUTOINCREMENT, equipment TEXT NOT NULL, start REAL NOT NULL, end REAL NOT NULL, owner TEXT)")
        self.conn.commit()

    def create(self, record):
        import workshop
        v = workshop.validate_order(record)
        with self.lock:
            self.conn.execute("BEGIN IMMEDIATE")
            try:
                self.conn.execute("INSERT INTO orders (id,data,version) VALUES (?,?,1)", (v["id"], json.dumps(v)))
                self.conn.commit()
            except sqlite3.IntegrityError:
                self.conn.rollback()
                raise ValueError("duplicate id")
        out = dict(v); out["version"] = 1
        return out

    def get(self, id):
        cur = self.conn.execute("SELECT data,version FROM orders WHERE id=?", (id,))
        row = cur.fetchone()
        if not row:
            return None
        o = json.loads(row[0]); o["version"]=row[1]
        return o

    def update(self, id, patch, expected_version):
        import workshop
        with self.lock:
            self.conn.execute("BEGIN IMMEDIATE")
            try:
                cur = self.conn.execute("SELECT data,version FROM orders WHERE id=?", (id,))
                row = cur.fetchone()
                if not row:
                    self.conn.rollback()
                    raise ValueError("missing")
                if row[1] != expected_version:
                    self.conn.rollback()
                    raise ValueError("stale version")
                base = json.loads(row[0])
                merged = dict(base)
                merged.update(patch or {})
                merged.pop("version", None)
                nv = workshop.validate_order(merged)
                if base.get("status") != nv.get("status"):
                    workshop.transition(base, nv["status"])
                newver = row[1] + 1
                cur = self.conn.execute("UPDATE orders SET data=?,version=? WHERE id=? AND version=?", (json.dumps(nv), newver, id, expected_version))
                if cur.rowcount == 0:
                    self.conn.rollback()
                    raise ValueError("stale version")
                self.conn.commit()
            except Exception:
                try:
                    self.conn.rollback()
                except Exception:
                    pass
                raise
            out = dict(nv); out["version"]=newver
            return out

    def reserve(self, equipment, start, end, owner):
        if isinstance(start,bool) or isinstance(end,bool):
            raise ValueError("bad")
        if not (isinstance(start,(int,float)) and isinstance(end,(int,float))):
            raise ValueError("bad")
        if not (math.isfinite(start) and math.isfinite(end)):
            raise ValueError("bad")
        if not (start < end):
            raise ValueError("bad")
        with self.lock:
            self.conn.execute("BEGIN IMMEDIATE")
            try:
                cur = self.conn.execute("SELECT 1 FROM reservations WHERE equipment=? AND start < ? AND ? < end", (equipment, end, start))
                if cur.fetchone():
                    self.conn.rollback()
                    raise ValueError("overlap")
                cur = self.conn.execute("INSERT INTO reservations (equipment,start,end,owner) VALUES (?,?,?,?)", (equipment,start,end,owner))
                self.conn.commit()
                return cur.lastrowid
            except Exception:
                try:
                    self.conn.rollback()
                except Exception:
                    pass
                raise
