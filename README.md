# DGX Station Token Factory

Token Factory runs a swarm of AI workers on DGX Station hardware and shows their work in a shared dashboard called the **constellation**. A worker uses a model and tools to produce something you can inspect. In the Windows fleet, for example, the architecture worker edits a house in FreeCAD, while the aerodynamics worker runs a CPU solver and compares airfoil pressure fields in ParaView.

This repository contains the **constellation dashboard, worker and workload source, monitoring dashboards, deployment launchers and verification tools**. The [runtime guide](runtime/README.md) maps each component to its source directory. Use it to check that a Station can turn a local model request into a visible result, or to commission a fleet with the platform media supplied by your deployment team.

Browse the [complete workload catalog](WORKLOADS.md) for the assignments, source, starting data and platform ownership of each agent.

## Start here with a deployment agent

**Have a coding agent deploy Token Factory.** Give it this checkout, terminal access to the intended target and the [deployment runbook](agent_deploy.md). The deployment agent runs the installer and checks the evidence. The swarm workers it commissions do the demo work.

Copy this request into your deployment agent’s chat for a first run.

> Read `agent_deploy.md` and deploy the standard fleet on the designated installation targets. Detect the platform, verify the release checksum and use the guided setup to collect private site settings. Preview the plan before provisioning. Verify each worker publishes fresh output in the constellation and report which models served inference. If the targets already serve a live demo, run the isolated rehearsal there and reserve full provisioning for dedicated targets.

### Choose the deployment mode

| Mode | When to use it | What success looks like |
| --- | --- | --- |
| **Rehearsal** | An existing Station has OpenCode and a running, local OpenAI-compatible inference service. | One native worker reads four quantities, adds them and writes an HTML report. The isolated constellation viewer displays that report, and its downloadable bytes match the receipt. Reusing the same directory reopens the result. A fresh directory starts a new task. |
| **Fleet** | You have dedicated installation targets and the matching release media. | The launcher provisions the platform, starts its workers and checks for newly published, downloadable work. Windows also requires evidence from the two native desktop guests. |

**Windows ARM** uses one Station with WSL2 and two Hyper-V guests for the full fleet. **Linux ARM64** uses a core and a peer for the full fleet. Start the Linux launcher on the core. [Windows launcher ZIP](dist/one-click/Deploy-Swarm-Windows.zip) · [Linux launcher](dist/one-click/deploy-swarm-linux.run) · [Package checksums](dist/one-click/SHA256SUMS)

**Prepared deployment** — Give your deployment agent the [runbook](agent_deploy.md#one-launch-on-a-prepared-site), verified package and private site profile. The launchers can proceed directly from guided setup. A saved fleet profile starts provisioning on launch. On any active demo use only rehearsal mode or the offline checks `-SelfTest` on Windows and `--self-test` on Linux.

Isolated rehearsals have passed on both platforms. End-to-end installation on clean hardware still awaits qualification. A full installation requires separately supplied model weights, guest media and site integration files. The runbook lists the inputs for each platform. [Rehearsal receipts](dist/one-click/qualification/) · [Fleet prerequisites](agent_deploy.md)

**Windows GB300 driver setup.** When the GB300 is running TCC, the elevated fleet installer selects MCDM for the next boot. If prompted, reboot Windows and reopen the installer with the same profile. Run `.\Deploy-Swarm-Windows.exe -CheckBenchmarkReady` before measuring inference. See the [driver setup and verification guide](agent_deploy.md#check-the-windows-gb300-before-benchmarking).

## How to change things

| What you want to change | Where to make the edit |
| --- | --- |
| Choose the rehearsal model and local endpoint, change the fleet peer, or move site media | Edit the **private site profile** created at setup. On Windows it lives at `%LOCALAPPDATA%\DGXTokenFactory\site.windows.json`. On Linux it normally lives at `~/.config/dgx-token-factory/site.linux.json` and follows `XDG_CONFIG_HOME`. On Windows, rehearsal model and CLI settings are resolved inside the selected WSL distribution. |
| Change defaults for future installations | Edit the matching [platform and mode template](one-click/profiles/). Supply addresses, host identities and machine-specific values during setup. Keep credentials in the host credential store or SSH agent. |
| Change the rehearsal assignment | Edit the worker prompt and the result checks together in [commission.py](one-click/commission.py). Use a fresh rehearsal directory to exercise the change. |
| Change what a fleet worker builds | Edit the [worker assignments](runtime/components/assignments/briefs/) and matching platform runtime or lab tools. Rebuild the launch packages and stage the new release. The rehearsal prompt controls only the commissioning task. |
| Change provisioning or acceptance | Edit the [Windows fleet installer](one-click/Windows-Fleet.ps1), [Linux fleet installer](one-click/linux_install.py) or [fresh-publication verifier](one-click/fleet_verify.py). |
| Change the fleet overview, project interaction or native backend | Use [the runtime source map](runtime/README.md). The release materializer combines shared files with the platform version. |
| Change how the rehearsal result appears | Edit the shared HTML and CSS or the platform-specific JavaScript in the [project viewer](one-click/viewer/). |

Use a new rehearsal directory when changing the model, endpoint or CLI. For source or template changes, rebuild the packages, verify their checksums and run a fresh rehearsal from the rebuilt package. For an in-progress fleet installation, resume with its original profile so the journal can verify ownership. [Build instructions](agent_deploy.md#rebuild-from-source)

### Fleet setup

Press Enter at the launcher's first prompt to deploy the standard fleet. Linux starts Beam and Muse-Glimmer on two DGX Stations. Windows ARM starts GLM 5.3 Flash. The default keeps the local routing policy and asks for an optional NVIDIA Inference Hub key. External inference starts off in the default deployment.

Choose **custom** to add an OpenAI-compatible inference provider. The wizard asks for its API base URL, private API key, ordered model IDs, context limits, concurrency and Switchyard policy. Choose when to go hosted and whether to prefer model order or available capacity. The local platform models remain available for fallback. The dashboard reads model IDs from the backend and routing inventory.

Both installers include OpenShell Controller. Choose a password during setup or press Enter for `password`. **Change the default password** in the controller UI under `/setup-account`. The deployment agent checks an authenticated login. The site still supplies the model weights, platform media and enrollment dependencies listed in the runbook.

Agent/Workload customization is not available in this deployment. After deployment leverage your agent to change workloads OR change them manually.

See [Customizing agents and desktop guests](CUSTOMIZE_WORKLOADS.md) for the post-deployment workflow.
