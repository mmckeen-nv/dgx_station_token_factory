# DGX Station Token Factory

Token Factory runs a swarm of AI workers on DGX Station hardware and shows their work in a shared dashboard called the **constellation**. A worker uses a model and tools to produce something you can inspect. In the Windows fleet, for example, the architecture worker edits a house in FreeCAD, while the aerodynamics worker runs a CPU solver and compares airfoil pressure fields in ParaView.

This repository contains the **constellation dashboard, worker and workload source, monitoring dashboards, deployment launchers and verification tools**. The [runtime guide](runtime/README.md) maps each component to its source directory. Use it to check that a Station can turn a local model request into a visible result, or to commission a fleet with the platform media supplied by your deployment team.

Browse the [complete workload catalog](WORKLOADS.md) for the assignments, source, starting data and platform ownership of each agent.

## Start here with a deployment agent

**Have a coding agent deploy Token Factory.** Give it this checkout, terminal access to the intended target and the [deployment runbook](agent_deploy.md). The deployment agent runs the installer and checks the evidence. The swarm workers it commissions do the demo work.

Copy this request into your deployment agent’s chat for a first run.

> Read `agent_deploy.md` and run an isolated rehearsal on the designated Station. Identify the platform, use the existing local inference service and create a private site profile outside the checkout. Use a fresh rehearsal directory. Verify the package checksum and preview the plan, then run the launcher. Open the returned project URL and confirm that the batch ID and total on screen match the receipt. Report the worker model, completed tools and artifact hash. Leave the running fleet online. If you need a missing site setting or access, tell me which one and let me supply it locally.

### Choose the deployment mode

| Mode | When to use it | What success looks like |
| --- | --- | --- |
| **Rehearsal** | An existing Station has OpenCode and a running, local OpenAI-compatible inference service. | One native worker reads four quantities, adds them and writes an HTML report. The isolated constellation viewer displays that report, and its downloadable bytes match the receipt. Reusing the same directory reopens the result. A fresh directory starts a new task. |
| **Fleet** | You have dedicated installation targets and the matching release media. | The launcher provisions the platform, starts its workers and checks for newly published, downloadable work. Windows also requires evidence from the two native desktop guests. |

**Windows ARM** uses one Station with WSL2 and two Hyper-V guests for the full fleet. **Linux ARM64** uses a core and a peer for the full fleet. Start the Linux launcher on the core. [Windows launcher ZIP](dist/one-click/Deploy-Swarm-Windows.zip) · [Linux launcher](dist/one-click/deploy-swarm-linux.run) · [Package checksums](dist/one-click/SHA256SUMS)

Isolated rehearsals have passed on both platforms. End-to-end installation on clean hardware still awaits qualification. A full installation requires separately supplied model weights, guest media and site integration files. The runbook lists the inputs for each platform. [Rehearsal receipts](dist/one-click/qualification/) · [Fleet prerequisites](agent_deploy.md)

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

### What setup can change

The rehearsal accepts the model ID advertised by a running local OpenAI-compatible endpoint. Full fleet installs use the serving and routing recipes from their platform media. Changing the managed model requires compatible weights, server configuration and broker routing. Addresses, media locations and sandbox worker selection belong in private site configuration. Use the [workload catalog](WORKLOADS.md) to choose workers.
