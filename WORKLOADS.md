# Agent workloads

The catalog lists the worker identity, assignment, source and supervisor on each platform. The same identity can run in a guest on Linux and in WSL on Windows. On Windows, AEC and CFD run in their own Windows guests.

| ID | Workload and assignment | Starting source | Linux | Windows |
| --- | --- | --- | --- | --- |
| `hermes-07` | [Concurrent Operations](runtime/components/assignments/briefs/hermes-07.md) | [workshop starter](runtime/components/assignments/starters/workshop/reference) | sandbox | sandbox |
| `hermes-08` | [Data Quality](runtime/components/assignments/briefs/hermes-08.md) | [workshop starter](runtime/components/assignments/starters/workshop/reference) | sandbox | sandbox |
| `hermes-09` | [Capacity Engineering](runtime/components/assignments/briefs/hermes-09.md) | [scheduler starter](runtime/components/assignments/starters/scheduler/reference) | sandbox | sandbox |
| `hermes-10` | [Retrieval Evaluation](runtime/components/assignments/briefs/hermes-10.md) | [atlas starter](runtime/components/assignments/starters/atlas/reference) | sandbox | sandbox |
| `opencode-01` | [Work Order Systems](runtime/components/assignments/briefs/opencode-01.md) | [workshop starter](runtime/components/assignments/starters/workshop/reference) | sandbox | sandbox |
| `opencode-02` | [Inventory & Reservations](runtime/components/assignments/briefs/opencode-02.md) | [workshop starter](runtime/components/assignments/starters/workshop/reference) | sandbox | sandbox |
| `opencode-03` | [Temporal Knowledge](runtime/components/assignments/briefs/opencode-03.md) | [atlas starter](runtime/components/assignments/starters/atlas/reference) | sandbox | sandbox |
| `opencode-04` | [Grounded Retrieval](runtime/components/assignments/briefs/opencode-04.md) | [atlas starter](runtime/components/assignments/starters/atlas/reference) | sandbox | sandbox |
| `opencode-05` | [Urban 6G Radio Lab](runtime/components/assignments/briefs/opencode-05.md) | [placement_study.py](runtime/components/labs/6g-network-planning-20261208/placement_study.py) | sandbox | sandbox |
| `opencode-06` | [Experiment Pipelines](runtime/components/assignments/briefs/opencode-06.md) | [scheduler starter](runtime/components/assignments/starters/scheduler/reference) | sandbox | sandbox |
| `opencode-07` | [Injection Tooling](runtime/components/assignments/briefs/opencode-07.md) | [fieldbox starter](runtime/components/assignments/starters/fieldbox/reference), [manufacturing.py](runtime/shared/work/worker-labs-20261104/staged-v3/worker-kit/manufacturing.py) | sandbox | sandbox |
| `openclaw-01` | [Corpus Engineering](runtime/components/assignments/briefs/openclaw-01.md) | [atlas starter](runtime/components/assignments/starters/atlas/reference) | sandbox | sandbox |
| `openclaw-02` | [Citation Assurance](runtime/components/assignments/briefs/openclaw-02.md) | [atlas starter](runtime/components/assignments/starters/atlas/reference) | sandbox | sandbox |
| `openclaw-03` | [Experiment Operations](runtime/components/assignments/briefs/openclaw-03.md) | [scheduler starter](runtime/components/assignments/starters/scheduler/reference) | sandbox | sandbox |
| `openclaw-04` | [Global Logistics](runtime/components/assignments/briefs/openclaw-04.md) | [scheduler starter](runtime/components/assignments/starters/scheduler/reference), [simulations.py](runtime/shared/work/worker-labs-20261104/staged-v3/worker-kit/simulations.py) | sandbox | sandbox |
| `openclaw-05` | [Automotive Forming](runtime/components/assignments/briefs/openclaw-05.md) | [fieldbox starter](runtime/components/assignments/starters/fieldbox/reference), [automotive_door.py](runtime/shared/work/worker-labs-20261104/staged-v3/worker-kit/automotive_door.py) | sandbox | sandbox |
| `openclaw-06` | [Airless Tire Engineering](runtime/components/assignments/briefs/openclaw-06.md) | [build.py](runtime/components/labs/tire-cad-lab/build.py) | sandbox | sandbox |
| `openclaw-07` | [Storage Reliability](runtime/components/assignments/briefs/openclaw-07.md) | [workshop starter](runtime/components/assignments/starters/workshop/reference) | sandbox | sandbox |
| `ubuntu-01` | [AEC Design Studio](runtime/components/assignments/briefs/ubuntu-01.md) | [aec_geometry.py](runtime/linux/work/fleet-project-work-20261027/aec_geometry.py), [cliff_house_FREECAD_MASTER.FCStd](runtime/components/assignments/media/cliff-house/cliff_house_FREECAD_MASTER.FCStd), [Windows desktop brief](runtime/components/guests/windows-aec-pilot/brief.txt) | guest | guest |
| `ubuntu-02` | [Spaceflight Mission Lab](runtime/components/assignments/briefs/ubuntu-02.md) | [ephemeris.py](runtime/shared/work/spaceflight-fleet-20261103/staged/source/ephemeris.py) | guest | sandbox |
| `ubuntu-03` | [Drug Discovery](runtime/components/assignments/briefs/ubuntu-03.md) | [esol starter](runtime/components/assignments/starters/esol/reference) | guest | sandbox |
| `ubuntu-04` | [Robotics Control Lab](runtime/components/assignments/briefs/ubuntu-04.md) | [isaac_training.py](runtime/components/labs/microduck-station/isaac_training.py) | guest | sandbox |
| `ubuntu-05` | [Fusion Reactor Lab](runtime/components/assignments/briefs/ubuntu-05.md) | [equilibrium.py](runtime/shared/work/fusion-pulse-lab/worker/equilibrium.py) | guest | sandbox |
| `ubuntu-06` | [Responsible AI & Governance](runtime/components/assignments/briefs/ubuntu-06.md) | [governance starter](runtime/components/assignments/starters/governance/reference), [review.py](runtime/components/assignments/starters/governance/reference/review.py) | guest | sandbox |
| `windows-01` | [Automotive Works](runtime/components/assignments/briefs/windows-01.md) | [vehicle_rules.py](runtime/shared/work/automotive-factory/vehicle_rules.py) | guest | sandbox |
| `windows-02` | [Quantum Lab](runtime/components/assignments/briefs/windows-02.md) | [quantum starter](runtime/components/assignments/starters/quantum/reference) | guest | sandbox |
| `windows-03` | [Earth Observation](runtime/components/assignments/briefs/windows-03.md) | [terrain starter](runtime/components/assignments/starters/terrain/reference) | guest | sandbox |
| `windows-04` | [Molecular Properties](runtime/components/assignments/briefs/windows-04.md) | [esol starter](runtime/components/assignments/starters/esol/reference) | guest | sandbox |
| `windows-05` | [Manufacturing Design](runtime/components/assignments/briefs/windows-05.md) | [manufacturing.py](runtime/shared/work/worker-labs-20261104/staged-v3/worker-kit/manufacturing.py) | guest | sandbox |
| `windows-06` | [Plasma Transport](runtime/components/assignments/briefs/windows-06.md) | [plasma starter](runtime/components/assignments/starters/plasma/reference) | guest | sandbox |
| `cfd-01` | [Airfoil CFD](runtime/components/guests/windows-cfd-pilot/brief.txt) | [Start-Solve.ps1](runtime/components/guests/windows-cfd-pilot/Start-Solve.ps1), [media-manifest.json](runtime/components/guests/windows-cfd-pilot/media-manifest.json) | — | guest |

## Deploy or edit a workload

Set `sandbox_agents` in the private fleet profile to `all` or comma-separated worker IDs from the table. The launcher validates the selection before provisioning. Linux always commissions its twelve guests. Windows always commissions AEC and CFD. The choice applies to a new installation. An existing installation is bound to its original profile by its installation journal.

The [machine-readable catalog](runtime/components/assignments/catalog.json) is the inventory used for selection and source checks. Edit the linked brief to change the task. Change solver code or starting fixtures in the linked source directory. Each release packages the catalog and the corresponding platform source. The operator supplies inference weights, OS media, tool installations and the platform enrollment kit.

The workshop, scheduler, retrieval and CAD starters contain the synthetic inputs and reference programs used by the deployed workers. The solar-system dynamics, fusion equilibrium, radio placement, factory simulation, tire CAD and robotics workloads have their own source trees. Scientific applications need their documented tools and data installed in the worker image. A successful source check establishes that the files shipped. A fresh publication or guest receipt establishes that the worker ran.

### Scientific inputs

- AEC includes the [original FreeCAD master and license](runtime/components/assignments/media/cliff-house/). Place the master in the pilot kit before seeding the guest.
- CFD includes the [SU2, Gmsh, ParaView and NACA 0012 download manifest](runtime/components/guests/windows-cfd-pilot/media-manifest.json) with SHA-256 hashes.
- For ESOL and terrain, run `python3 runtime/components/assignments/fetch_inputs.py esol DATA_DIRECTORY` and repeat with `terrain`. It checks the exact CSV or decompressed elevation tile against its deployed digest. Windows fleet setup stages the files automatically for selected workers. Set `scientific_inputs` to `public` or to an absolute WSL directory containing these offline inputs. Linux guest images obtain them from the kit.
- The radio lab includes [city selection, acquisition and source attribution](runtime/components/labs/6g-city-propagation-20261119/geodata/) and the [placement source pins](runtime/components/labs/6g-network-planning-20261208/placement_source_pins.json). Provision the matching city/ray-tracing assets before starting the radio worker.
