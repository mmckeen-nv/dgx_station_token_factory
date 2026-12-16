# A 30-demo program for both Stations

The live lineup keeps Fusion Reactor Lab, AEC Design Studio, Robotics Control Lab, Airfoil CFD Lab, Automotive Works and Urban 6G Radio Lab. The other 24 slots are proposals. No new agent is needed. Spaceflight keeps its existing viewer.

## What is repeated today

The [deployment catalog](runtime/components/assignments/catalog.json) shows that 18 of the 24 remaining slots share five starting projects. Their briefs differ, but a presenter often has to explain how two similar-looking outputs represent different jobs. This is a source audit. It does not certify individual agent results.

| Current starting point | Slots | Recommendation |
|---|---:|---|
| Workshop order service | 5 | Keep one as a reproducible debugging exercise. Give code generation, data repair and disaster recovery different inputs and tools. |
| Atlas document retrieval | 5 | Separate retrieval tuning, permit review, change analysis, drawing extraction and procurement. Each needs its own evidence and grading set. |
| Scheduling engine | 4 | Move from variations on a scheduling exercise to physical cooling, chip layout, electrical service and supply constraints. |
| Fieldbox CAD | 2 | Give the two engineering teams different physical tests for molding and forming. |
| ESOL solubility | 2 | Replace the duplicate tasks with materials selection problems that have separate measurements and constraints. |
| Individual projects | 6 | Keep Spaceflight, extend tire CAD, manufacturing, quantum and Earth observation with independent tests, and replace the diffusion example to reduce overlap with Fusion. |

## First four builds

| Priority and current slot | Proposed assignment | What the audience sees | How to judge the work |
|---|---|---|---|
| 1 · Work Order Systems · opencode-01 | **Code generation — rail dispatch simulator.** Generate a Python dispatch engine for a real station timetable and a documented track plan. Start with a late inbound train and closed platform. | A time–distance chart and platform occupation diagram change as the agent writes the scheduling code. Replay the same disruption under both policies. | A separate checker rejects conflicting routes, infeasible travel times and disappeared trains. Rank valid plans by passenger delay and missed transfers on withheld disruptions. |
| 2 · Inventory & Reservations · opencode-02 | **Code generation — warehouse picking.** Generate a C++ multi-robot planner from a warehouse map, orders and charging rules. Compile it and run it against a reference planner. | A top-down playback shows actual robot routes, blocked aisles, queues at pack stations and charging stops. | Replay every move independently. Require no collisions or negative charge, conserve all items and compare orders per hour, p95 latency and distance on unseen orders. |
| 3 · Grounded Retrieval · opencode-04 | **Knowledge worker — engineering change review.** Index an approved set of versioned product manuals, service bulletins and parts lists. Answer which serial numbers and procedures a change affects. | A brief beside the highlighted source pages. Select a passage to open the exact revision, page and table row. Show conflicts and unanswered questions. | Hold back expert-labeled questions and obsolete revisions. Score evidence precision, correct revision and abstention on questions with insufficient evidence. |
| 4 · Concurrent Operations · hermes-07 | **Developer — diagnose a production regression.** Give the agent a local order-service repository, a failing integration test and an OpenTelemetry trace. Require a reproducer, small patch and test. | Native diff, failing then passing test, and before/after waterfall of the same request under load. | An independent runner replays duplicate submissions, cancellation and restart. Reject lost orders, disabled tests and latency improvements obtained by dropping requests. |

Build each in a disposable project with its own baseline, read-only fixtures and independent evaluator. Start with the four above because they cover distinct audiences and can run without a second GPU. Use the same inputs, resource limits and test seeds on both Stations. Keep solution code and withheld cases outside the agent's initial prompt. Always label generated scenarios.

## Remaining twenty slots

| Current slot | Proposed workload and input | Visible decision and acceptance check |
|---|---|---|
| Data Quality · hermes-08 | **Reconcile an equipment fleet.** Join purchase orders, serial-number scans and maintenance records in DuckDB. Include duplicates, returns and uncertain matches. | Inspect a mismatched machine back to its source rows. Measure false merges, unresolved cases and exact inventory balance against a hidden ledger. |
| Capacity Engineering · hermes-09 | **Data center cooling.** Use OpenFOAM on a CPU mesh of racks, raised floor and a failed cooling unit. Optimize vent placement at fixed airflow. | Show temperature slices and recirculation paths. Compare worst inlet temperature, pressure drop, heat balance and sensitivity to mesh refinement. |
| Retrieval Evaluation · hermes-10 | **Document search benchmark.** Tune retrieval over technical manuals with scanned diagrams, captions and tables. | Compare ranked pages for a missed query. Measure held-out recall at five, ranking quality, index size and p95 search time. Keep the test judgments private. |
| Temporal Knowledge · opencode-03 | **Building permit review.** Use a fixed set of public zoning amendments, parcel polygons and dated applications. | Display the buildable area at two dates with links to the effective clauses. Check area against hand-calculated parcels and flag ambiguous exceptions for review. |
| Experiment Pipelines · opencode-06 | **Chip implementation.** Generate or modify a small image-processing block in Verilog. Simulate, synthesize and place it with Verilator, Yosys and OpenROAD. | Compare decoded test images and routed die views. Require bit-exact outputs before comparing cell area, timing slack and congestion under one timing constraint. |
| Injection Tooling · opencode-07 | **Mold cooling design.** Use a supplied mold solid, heater load and inlet conditions. Generate channel paths in FreeCAD and run a thermal solve. | Show the cutaway and temperature spread at ejection. Reject intersecting passages and thin walls. Report time to target temperature and pressure cost. |
| Corpus Engineering · openclaw-01 | **Digitize engineering drawings.** Process scanned drawing packs with OCR, table extraction and revision matching. | Show extracted dimensions on the scanned sheet. Score revision, units and tolerance accuracy on manually transcribed sheets. Send low-confidence readings for review. |
| Citation Assurance · openclaw-02 | **Supplier bid comparison.** Read quote PDFs and spreadsheets for one bill of materials, normalize units, currency dates and minimum buys. | Produce a traceable comparison workbook. Click a number back to a quote line. Verify totals and flag missing terms, excluded freight and expired bids. |
| Experiment Operations · openclaw-03 | **Power-grid outage recovery.** Use a standardized distribution feeder and time-series load in pandapower. Try switching and limited storage dispatch. | Show unserved loads and voltage changes. Compare energy restored, overload minutes and switching count under identical contingencies. |
| Global Logistics · openclaw-04 | **Automotive supply disruption.** Use the factory component list, shipment schedules and a port closure in an independent replay. | Compare a rerouted shipment map and line stoppages. Report delivered vehicles, lateness and expedited freight with inventory conservation. |
| Automotive Forming · openclaw-05 | **Sheet-metal springback.** Simulate bend and unload on a documented forming benchmark in a nonlinear finite-element solver. | Overlay the unloaded profile and target. Score deviation, force curve and mesh sensitivity before trying die compensation. |
| Airless Tire Engineering · openclaw-06 | **Wheel structure optimization.** Keep the physical problem. Require a new load path in CAD, an exported mesh and a matched radial compression solve. | Show actual deformed geometry and force–deflection curves. Check mass, stiffness, strain and refinement. Reject relabeled shapes and spokes differing only in count. |
| Storage Reliability · openclaw-07 | **Database recovery.** Replay interrupted transactions on disposable SQLite copies under controlled write and checkpoint policies. | Show committed versus recovered rows and a replay timeline. Require integrity checks, no loss of acknowledged writes, measured recovery time and write cost. |
| Spaceflight Mission Lab · ubuntu-02 | **Keep the existing interactive UI.** Have the agent optimize departure time and a transfer under fixed mission constraints. | Scrub the baseline and candidate trajectories. Check arrival error, time of flight, delta-v and integration error using an independent propagation. |
| Drug Discovery · ubuntu-03 | **Battery materials screening.** Replace the generic discovery presentation with a reproducible search across a curated public crystal-property table. | Show unit cells and a stability-versus-performance plot, then reveal withheld measurements. Score top-k recovery and prediction error by material family. |
| Quantum Lab · windows-02 | **Quantum compiler.** Map circuits onto a constrained coupling graph with Qiskit and simulate noise on CPU. | Show inserted swaps and before/after bit distributions. Verify noiseless equivalence on small circuits and compare two-qubit gate count and noisy success over fixed seeds. |
| Earth Observation · windows-03 | **Flood extent mapping.** Use co-registered before/after radar scenes, terrain and a labeled flood extent. | Drag a map divider to inspect errors. Compare intersection-over-union and false positives on a second watershed, with permanent water excluded. |
| Molecular Properties · windows-04 | **Structural materials selection.** Evaluate alloys and cross sections for a weight-constrained machine frame using a documented material library and measured loads. | Show a deflection map and candidate mass, cost and stiffness. Check against a hand solution and independently recompute constraints for the finalist. |
| Manufacturing Design · windows-05 | **CNC process planning.** Generate toolpaths for a supplied fixture in FreeCAD CAM and simulate stock removal offline. | Scrub stock removal, then compare remaining stock to CAD. Reject gouges and clamp collisions before comparing cycle time and tool changes. No machine connection. |
| Plasma Transport · windows-06 | **Wind farm wake optimization.** Use a coastal wind rose, site boundary and published turbine curves in FLORIS. | Show wake deficits by direction as turbines move. Compare annual energy under identical wind bins, fixed count, spacing and exclusion zones. |

## Demo acceptance

- Start the current project beside the native agent. Display a real source change, solve, test or measurement, with separate states for running, waiting, failed and complete.
- Show an intact baseline and candidate with matched inputs. Publish a negative result when it is measured. A changed caption or illustration cannot count as progress.
- Require reproducible evidence including tool version, input hash, command, duration, exit status, output hashes and units. Include data source, redistribution terms and limitations in the project.
- After a verified cycle, allow two minutes for inspection. Start a fresh case, retain bounded evidence, and respect operator holds. An interrupted solve resumes or reports failure. It never counts as success.
- Qualify both platforms using a new agent-authored result, a responsive return to the constellation, and model traffic attributed to the same worker ID. Guest and GPU adapters may differ. No model names, local addresses or secrets belong in project code.
