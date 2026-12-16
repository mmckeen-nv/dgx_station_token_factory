# Rail Dispatch

Create dispatch.py with def dispatch(trains, closure) returning a list of all integer train IDs, once each, in departure priority order. Each train is a dict with id, due, ready, dwell (minutes), riders, connection (minute cutoff). closure is (platform_index, start, end). Choose your own algorithm to reduce passenger delay vs scheduled order under the blocked platform and late arrivals. Synthetic two-platform terminal, one shared exit with four-minute separation. The runner assigns the earliest feasible platform and checks all moves. Inspect rail() for exact rules.

Use the run ID and benchmark commands supplied by your supervisor. Run the baseline, execute your own proposal, check the matched trials, and publish only measured results.
