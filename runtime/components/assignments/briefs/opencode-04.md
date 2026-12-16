# Engineering Change Review

Build a retrieval function retrieve.py, def retrieve(question, docs), returning the single best integer page number or None for insufficient evidence. docs is a list of dicts with page, model, part, rev, low, high, action, notice, state. Read service-manual.json. Build an index or ranking method matching product, component, serial range and current release. Questions like 'What is the current relay action for K2 serial 1002?' require exact citations. The runner generates the answer only from the passage you retrieve. Rehearse uncovered serials and obsolete documents. This is a simulated technical manual, no external lookups.

Use the run ID and benchmark commands supplied by your supervisor. Run the baseline, execute your own proposal, check the matched trials, and publish only measured results.
