# Production Debugging

Diagnose the SQLite order regression. The initial orders.py process(db, events) mishandles conflicting retries and executes excessive reads. Reproduce with test before editing. Patch orders.py, preserving the interface. Persist the first event per ID across calls, ignore duplicate IDs including conflicting retries, commit and return the aggregate quantity by SKU across all saved rows. Target <=10 SQL reads across three phases combined. Add test_orders.py with a regression test and run it. Inspect debug() for replay and latency instrumentation. Keep original.py intact.

Use the run ID and benchmark commands supplied by your supervisor. Run the baseline, execute your own proposal, check the matched trials, and publish only measured results.
