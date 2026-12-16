# Changing agents and VMs after deployment

Deployment installs the standard fleet. Linux has 18 fleet sandboxes, 11 guest demos and a dedicated CPU sandbox for Airfoil. Windows has 28 WSL workers plus the native AEC and CFD guests. The [workload catalog](WORKLOADS.md) maps each ID to its commission, source and owner. Begin with the platform column. For example, `ubuntu-01` is the AEC identity on both platforms, but the Windows AEC task belongs to Hermes Desktop in a Hyper-V guest.

## Change an existing assignment

1. Identify the worker in the catalog and open its current project and native session in the constellation. Record what it is running, where it saves work and which supervisor owns the next turn.
2. Edit the linked commission in `runtime/components/assignments/briefs`, or the guest-specific brief listed in `runtime/components/assignments/catalog.json`. Specify the input, the real application or solver, the output and an observable acceptance check. Keep data acquisition and tool installation in the image or deployment environment.
3. Change starter files under `runtime/components/assignments/starters` or the linked lab source. If paths, tools or ownership change, update the catalog entry as well. Treat generated deliverables and the last verified project as worker state.
4. Render the release into a fresh directory as described in [agent_deploy.md](agent_deploy.md). From there run `python3 components/assignments/workloads.py linux --check-release .` or use `windows`. Run the affected program against a disposable workspace and inspect its result.
5. Apply the changed commission at the existing supervisor’s next safe boundary. On Windows WSL the runtime copy is `workers/<id>/state/commission.txt` below the configured worker state root. On Linux Docker, inspect the worker’s mounted `inputs/STANDING-BRIEF.md` under the autonomous fleet. Update the source and runtime copy so the next deployment preserves the edit. Start one new turn through that worker’s supervisor.
6. Verify the new native session used the intended application. Open its freshly published project in the constellation, inspect the output and compare its timestamp and digest with the previous run. A changed label or heartbeat alone cannot establish this.

## Change a desktop guest

For Windows AEC, edit the guest brief and FreeCAD macro in `runtime/components/guests/windows-aec-pilot`. Work on a copy of the original house. Verify Hermes saves a revision and that FreeCAD can reopen it. For Windows CFD, change the case or brief in `runtime/components/guests/windows-cfd-pilot`. Preserve the NACA 0012 baseline, run the solver and verify both pressure fields in ParaView. Stage guest tools using the kit’s existing installer, then inspect the real guest desktop and its observer receipt.

For Linux-hosted Ubuntu or Windows guests, use the role, commission, provisioning and publication paths in the rendered `work/vm-workloads-20261028` and `work/windows-fleet-20261030` trees. Retain each guest’s existing identity and route. Rehearse changes to guest images on an isolated clone before replacing installed tools.

## Add or retire a workload

A roster change affects the supervisor, its broker identity, publisher, dashboard registry and acceptance set. Update the platform roster, task names, assignment catalog and appropriate guest observer together. On Windows, keep a native desktop identity out of the WSL enabled-worker list. Test the full path from first model request to a newly downloadable artifact in an isolated installation. Store site addresses, credentials and licensed media outside the repository.

To delegate an edit, give your agent the platform, worker ID and expected visible result. For example, ask it to change the CFD experiment in an isolated guest, preserve the reference case, verify a fresh candidate solve in ParaView and report the session and artifact receipt.
