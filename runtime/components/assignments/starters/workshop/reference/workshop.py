import copy

VALID_STATUSES = {"new", "assigned", "in_progress", "done", "canceled"}
TRANSITIONS = {
    "new": {"assigned", "canceled"},
    "assigned": {"in_progress", "canceled"},
    "in_progress": {"done", "assigned"},
    "done": {"assigned"},
    "canceled": set(),
}


def validate_order(record):
    if not isinstance(record, dict):
        raise ValueError("record must be a dict")
    out = copy.deepcopy(record)
    for f in ("id", "title", "equipment"):
        if f not in out:
            raise ValueError(f"missing {f}")
        if not isinstance(out[f], str) or out[f] == "":
            raise ValueError(f"{f} must be nonempty string")
    if "priority" not in out:
        raise ValueError("missing priority")
    p = out["priority"]
    if isinstance(p, bool) or not isinstance(p, int):
        raise ValueError("priority must be int")
    if p < 1 or p > 5:
        raise ValueError("priority out of range")
    if "status" not in out:
        raise ValueError("missing status")
    if out["status"] not in VALID_STATUSES:
        raise ValueError("invalid status")
    return out


def transition(record, next_status):
    r = validate_order(record)
    cur = r["status"]
    if next_status not in TRANSITIONS.get(cur, set()):
        raise ValueError(f"invalid transition {cur}->{next_status}")
    r["status"] = next_status
    return r


def export_csv(records):
    import csv, io
    buf = io.StringIO()
    w = csv.writer(buf, quoting=csv.QUOTE_MINIMAL)
    w.writerow(["id", "title", "equipment", "priority", "status"])
    for rec in records:
        v = validate_order(rec)
        row = []
        for col in ("id", "title", "equipment", "priority", "status"):
            val = v[col]
            s = str(val)
            if s and s[0] in ("=", "+", "-", "@"):
                s = "'" + s
            row.append(s)
        w.writerow(row)
    return buf.getvalue()
