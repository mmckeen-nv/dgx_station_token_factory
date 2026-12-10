import json, socket, threading, time, tempfile, os, urllib.request, urllib.error
import workshop, storage, server

def main():
    results = {}
    db = tempfile.mktemp(suffix=".db")
    srv = server.make_server("127.0.0.1", 0, db)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    time.sleep(0.2)
    base = f"http://127.0.0.1:{port}"

    # health
    with urllib.request.urlopen(base+"/health") as r:
        results["health"] = json.loads(r.read())

    # create 20 orders
    created = 0
    for i in range(20):
        rec = {"id": f"DEMO-{i}", "title": f"Demo job {i}", "equipment": f"EQ-{i%5}", "priority": (i%5)+1, "status": "new"}
        data = json.dumps(rec).encode()
        req = urllib.request.Request(base+"/orders", data=data, headers={"Content-Type":"application/json"})
        try:
            with urllib.request.urlopen(req) as r:
                if r.status == 201:
                    created += 1
        except Exception as e:
            pass
    results["created"] = created

    # stale update demo
    st = storage.Store(db)
    st.create({"id":"STALE-1","title":"x","equipment":"E","priority":1,"status":"new"})
    st.update("STALE-1", {"status":"assigned"}, 1)
    stale_ok = False
    try:
        st.update("STALE-1", {"status":"done"}, 1)
    except ValueError:
        stale_ok = True
    results["stale_rejected"] = stale_ok

    # overlapping reservation
    rid1 = st.reserve("EQ", 0, 10, "a")
    overlap_ok = False
    try:
        st.reserve("EQ", 5, 15, "b")
    except ValueError:
        overlap_ok = True
    results["overlap_rejected"] = overlap_ok
    results["reservation_id"] = rid1

    # malformed json
    req = urllib.request.Request(base+"/orders", data=b"{bad", headers={"Content-Type":"application/json"})
    try:
        urllib.request.urlopen(req)
        results["malformed_status"] = 200
    except urllib.error.HTTPError as e:
        results["malformed_status"] = e.code

    # concurrency: 100 competing updates same version
    st2 = storage.Store(db)
    st2.create({"id":"CONC-1","title":"x","equipment":"E","priority":1,"status":"new"})
    successes = {"n":0}
    lock = threading.Lock()
    def worker():
        try:
            st2.update("CONC-1", {"status":"assigned"}, 1)
            with lock: successes["n"] += 1
        except ValueError:
            pass
    ts = [threading.Thread(target=worker) for _ in range(100)]
    for t in ts: t.start()
    for t in ts: t.join()
    results["concurrent_successes"] = successes["n"]

    # reservation race
    st3 = storage.Store(db)
    race_ok = 0
    def rworker():
        nonlocal race_ok
        try:
            st3.reserve("RACE", 0, 10, "o")
        except ValueError:
            pass
    # seed one
    try:
        st3.reserve("RACE", 0, 10, "seed")
    except ValueError:
        pass
    ts = [threading.Thread(target=rworker) for _ in range(20)]
    for t in ts: t.start()
    for t in ts: t.join()
    # count reservations
    cnt = st3.conn.execute("SELECT COUNT(*) FROM reservations WHERE equipment='RACE'").fetchone()[0]
    results["reservation_race_count"] = cnt

    srv.shutdown()
    srv.server_close()
    try: os.remove(db)
    except OSError: pass
    out = "/workspace/deliverables/W10/outputs/demo_results.json"
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w") as f:
        json.dump(results, f, indent=2)
    print(json.dumps(results, indent=2))

if __name__ == "__main__":
    main()
