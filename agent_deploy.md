# Deploy the DGX swarm

There are two deployment modes. Use **rehearsal** on a Station that is already serving a demo. It runs one new native OpenCode task through local inference and opens the resulting artifact in an isolated copy of that platform’s constellation project viewer. Use **fleet** on dedicated installation targets. It provisions services and guests and can install host packages, enable Windows features and change networking. For new sites follow [Clean installation](CLEAN_INSTALL.md) first. Both launchers default to that workflow. The integration scripts and prebuilt exports described in the compatibility sections apply only when you decline the clean path.

## Stage the dashboard and demo software

Both launch packages carry the platform runtime source, including the actual fleet overview and worker backend. From a checkout, use `python3 runtime/materialize.py PLATFORM --list-settings` to generate the private runtime profile. For a rehearsal beside a live swarm, use the isolated render and HTTP checks in the [runtime guide](runtime/README.md). These run independently of the full fleet provisioning steps. Fleet mode renders the Linux payload for each node and stages the Windows broker and dashboard inside the new WSL distribution. The separate renderer is useful for review and diagnostics.

## Which release to run

| Target | Start here | Execution account |
| --- | --- | --- |
| Windows ARM DGX Station | Extract the entire `Deploy-Swarm-Windows.zip` to a local folder. Open `Deploy-Swarm-Windows.exe`. | Use the Windows account that owns the WSL distribution. Use elevation under that account for fleet installation. |
| Linux dual DGX Station | On the core, run `chmod +x deploy-swarm-linux.run`, then `./deploy-swarm-linux.run`. | Use the intended fleet owner with Python 3.9 or later. Full installation requires the kit’s Ubuntu 24.04 ARM64 environment and noninteractive sudo and SSH. |

On first launch, choose rehearsal or fleet and enter the site settings. Setup writes a per-user profile under `%LOCALAPPDATA%\DGXTokenFactory` on Windows or `$XDG_CONFIG_HOME/dgx-token-factory` (normally `~/.config/dgx-token-factory`) on Linux. The guided launch offers to deploy immediately. Explicit configure mode only saves the profile. To explicitly start setup, use `-Configure` on Windows or `--configure` on Linux. To automate deployment, supply an external site JSON as shown below. Supply the peer identity, endpoint, model and local paths for your own installation. Keep all site profiles, credentials, private keys, deployment journals and native session logs outside version control. Use the host credential store or SSH agent for authentication. Check the archive against the separately supplied `SHA256SUMS` before extraction. These development packages are unsigned.

## One launch on a prepared site

Give the deployment agent this guide, the matching archive and its independently trusted SHA-256. Keep the private site profile outside the release. Launch with the explicit site argument below or save the profile under the per-user path. An adjacent `site.windows.json` or `site.linux.json` takes precedence when no argument is supplied. Use a trusted private directory for this option. A no-argument run with a prepared profile starts deployment. Never put a fleet profile next to a rehearsal launcher on a live host.

1. Check the external digest. Extract Windows into a fresh directory. Each launcher also checks its embedded file list for accidental release mixing. These checks do not authenticate unsigned downloads.
2. Run `.\Deploy-Swarm-Windows.exe -SelfTest` or `./deploy-swarm-linux.run --self-test` for offline checks. Use `-Plan` or `--plan` with the private profile to review the target. Neither command provisions hosts.
3. Only on dedicated targets, launch once with the prepared profile. Retain the same profile, owner, package, media and journal for retries. Stop if ownership, media, storage, trust or an existing deployment conflicts. Never clear an operator hold to pass commissioning.
4. Supply native sign-ins when prompted. Preserve the receipts, check a second LAN browser and qualify reboot recovery before handing over the fleet.

## Rehearse alongside a live fleet

1. Copy the matching rehearsal profile to a site JSON. Windows ships the template in `profiles`. To extract the Linux template from the launcher, run the following on the core.

   ```sh
   unzip -p deploy-swarm-linux.run profiles/rehearsal.linux.json > site.linux.json
   ```

2. Set `opencode` to the native CLI executable in the worker OS, `endpoint` to the local OpenAI-compatible loopback URL ending in `/v1`, and `model` to an exact ID returned by its `/models` endpoint. On Windows these paths and the loopback URL are **inside the selected WSL distribution**. Point `root` at a new private directory on the local Linux filesystem. The artifact catalog requires 20 GiB free. Use a different root for each independent test. The host needs its local inference service running and an installed OpenCode with its OpenAI-compatible provider available.
3. Preview the selected mode, then run it.

   **Linux**

   ```sh
   ./deploy-swarm-linux.run ./site.linux.json --plan
   ./deploy-swarm-linux.run ./site.linux.json
   ```

   **Windows PowerShell**

   ```powershell
   .\Deploy-Swarm-Windows.exe -Site .\site.windows.json -Plan
   .\Deploy-Swarm-Windows.exe -Site .\site.windows.json
   ```

4. Read the result JSON. Open its `url` on the Station. On Windows the WSL loopback listener is available to the host when WSL localhost forwarding is enabled. The project viewer must render the batch identifier and sum given by the receipt. Under `root/installation`, `receipt.json` contains the native session ID, model, completed tools, four input quantities, total and HTML SHA-256. The launcher compares the preview and downloadable bytes against the original worker-authored file.
5. Run the same command again. The session, batch ID and digest should stay the same. A different root must produce a new session and batch. Each rehearsal has a private catalog and an OS-assigned loopback port. The normal fleet overview uses its existing listener.

**Troubleshooting.** A missing model ID means to inspect the actual local server’s model list. If the CLI is missing, supply its executable path inside the selected OS. A failed tool, missing report, wrong batch/total or digest mismatch is a failed qualification. Inspect the isolated run directory, correct the cause and retry. Rehearsal never excuses an old result by refreshing its timestamp. To stop the preview, match the PID in `installation/listener.json` to the `rehearsal.py --serve` process and exact rehearsal root before terminating that process. Preserve the receipt for the deployment record.

## Check the Windows GB300 before benchmarking

From the extracted Windows kit on the host, run this check before measuring inference performance, including after a driver update or reboot.

```powershell
.\Deploy-Swarm-Windows.exe -CheckBenchmarkReady
if ($LASTEXITCODE -ne 0) { throw 'Defer benchmarking until MCDM is active on the GB300.' }
```

The check needs no site profile. It reads NVIDIA driver state, ignores the display GPU and succeeds only when it finds at least one GB300 and all GB300s report MCDM active. **Active now** is the mode in use. **Next boot** is the configured mode for the next boot. When both say MCDM, no restart is needed.

During elevated fleet installation, the launcher verifies the media and installation ownership, then queries the host again. For each GB300 running TCC with TCC selected for next boot, it runs `nvidia-smi -i <GB300-UUID> -dm 2 --no-driver-restart`. The UUID targets the compute card even if GPU numbering changes. The command defers activation so the display driver keeps running. Setup leaves other GPU models and WDDM devices alone.

If MCDM is already scheduled, setup skips the write. It checks the result by UUID and records pending cards in the local deployment journal. When a reboot is needed, coordinate it with the operator and reopen the installer with the same profile. Setup verifies activation before starting WSL and inference. It never forces a mode change or reboots automatically. If the driver rejects the command or verification fails, check Windows driver support and the current and next boot modes before retrying.

Configuration, rehearsal, `-Plan` and `-CheckBenchmarkReady` only read driver state. The fleet plan includes `driver.ready`, `driver.gpus` and `driver.warnings`.

## Compatibility mode for a previously prepared Windows fleet

Use `profiles/fleet.windows.json` as the site template. Supply absolute paths and trusted SHA-256 values. Zero digests in the template mark missing media. Stage the following before starting.

- A generalized WSL2 root filesystem with systemd, CUDA support for the GB300, the pinned local GLM service, model weights, broker, current UI, catalog, factory, native harness UI and 28 worker assignments. Supply the December release versions of the workers and project viewers.
- Two separately generalized and licensed Windows ARM VHDX files, one for AEC with FreeCAD and the original house, one for CFD with the CPU solver, ParaView and NACA 0012 input. Include the native Hermes Desktop runtime and each guest’s commissioning workflow. Provision fresh identities from site enrollment. Exclude historical outputs, credentials and active sessions from the media.
- A versioned site enrollment PowerShell script at `hostSetup.path`. The launcher invokes it as `-Site <absolute-profile> -Action Install` after importing WSL and creating the guests, then `-Action VerifyDesktops` after startup. Install must enroll service identities, configure the two guest routes, the WSL startup task, local GLM routing, Switchyard, authenticated desktop access and the site’s LAN listener. VerifyDesktops must wait for fresh native AEC save/reopen and CFD solver and ParaView evidence for the new site and fail with a nonzero exit code if either is missing. Keep site secrets in the designated host secret store.
- Unique distribution and VM names, sufficient disk for the input media and installed copies, and an unused deployment root. The built-in VM configuration uses Generation 2, Secure Boot, vTPM and internal networking.

### Windows provisioning details

Use a Windows Python 3 installation for the operator TLS check. Set `url` to the host LAN IPv4 overview URL on port 3110. Supply an absolute `operator_ca` PEM path for a private issuer. Issue a matching certificate for this host and enroll its own operator account. The installation check verifies the overview, certificate, login redirect and denial of anonymous access on 24400. It never submits an operator password.

- Use WSL2 NAT and an image with systemd, Linux curl and iproute2. The tested WSL build was 3.0.5.113. Optional `wslInstaller` fields are `path`, `sha256` and minimum `version` for an approved ARM64 MSI. On a new installation the launcher adds a missing experimental medium page setting, preserves other settings and checks page order 9. Resolve conflicting settings manually. Do not shut down another fleet to do this.
- Optionally set `gateway` and `address` on **both** guest objects to the first and second usable addresses of different private /30 networks. Prepare the guest side in the image or enrollment script. This enables host adapter setup, guest-only broker forwarding on 39108 and 39118, and loopback forwarding from 44311 and 44312 to the respective guest on 9118. Otherwise the site hook manages these networks.
- Optional `taskTemplates` entries each provide `name`, an absolute XML `path` and trusted `sha256`. Prepare task actions with the target paths. The installer registers the XML with the new interactive owner and logon trigger, preserving built-in service identities. The hook starts those tasks when their dependencies are ready. Omit these entries for tasks already managed by the hook.
- The host hook must supply the native local Switchyard listener on loopback 18111. Leave 18113 available for hosted Switchyard. The installer owns separate private WSL adapter ports 18114 and 18115, refreshes them under the owner account and resolves the gateway on each request. Do not copy an older relay task. Only local traffic is exercised by the installation stream probe. Configured hosted routes have separate canaries.
- The launcher checks model identity, health and Windows tokenization during warmup, allowing up to 30 minutes per endpoint. Sign into each guest worker desktop and supply PowerShell Direct credentials when prompted. Private credential XML is bound to this host and user. The launcher waits for a completed foreground Hermes turn, terminal use and matching fresh native cycle evidence before the site hook verifies desktops. The hook should inspect the same runs. AEC requires save, reopen and measurement. Airfoil requires different baseline and candidate fields and a comparison. Keep both guest sessions signed in.

Run `-Plan` first, then run the same EXE with the fleet profile as administrator. A required Windows reboot returns a diagnostic. After an approved reboot, sign into the same account and relaunch with the same profile. The phase journal lives under `root/deployment.json`. The launcher checks media hashes and machine identity on each run. If a crash left an unjournaled VM or WSL distribution, inspect its files and ownership before reconciling it. The launcher refuses names already owned by another deployment.

The WSL acceptance check takes an initial catalog inventory, waits for publications from the 28 expected workers and verifies new content hashes, task identity, download bytes and the project viewer. The two native desktop receipts are separate from this count. A timeout lists the workers still missing fresh output.

## Compatibility mode for an existing Linux deployment kit

For the native OpenClaw pane on the Linux core, provision a Unix socket capable `ttyd` at `/usr/bin/ttyd` or `work/sphere-dashboard/native-ui-state/ttyd` with its runtime libraries. Leave the standalone service disabled. The dashboard starts a private socket for the current supervised session. Verify that clicking a working OpenClaw agent shows its terminal alongside the project and that closing the pane releases the viewer.

Use the same release of the essentials kit on both nodes. The template is pinned to the SHA-256 of the **inner SHA256SUMS file** in the November 12 kit. Obtain the November 12 essentials kit from your deployment media store and verify its inner SHA256SUMS file against the profile. The kit’s external mirror, current runtime overlay, licensed guest media and model weights are separate inputs.

1. Stage the extracted essentials kit on both hosts. Use its `kit.py plan --role core` or `--role peer` to enumerate each role’s assets. Stage the role’s mirror in `source_dir`, or provide `mirror` for its HTTPS source. Include the locked model files for Muse on the core and Beam on both nodes. Supply the exact GPU CDI identity and cross-node fabric configuration.
2. Create a **kit site JSON for each node** with `payload/installer.py init-config`. Its arguments include `--output`, `--root`, `--role`, `--core-host`, `--peer-host`, `--core-fabric`, `--peer-fabric` and `--user`. Point each site at its model paths, GPU and verified Windows guest base. The installer checks its own site schema. The core site’s peer user and host must match the deployment profile.
3. Stage a checksum-pinned release overlay script on each node. Its interface is `bash current-runtime.sh <action> <kit-site-json>`. Implementations accept these actions.

   | Action | Required behavior |
   | --- | --- |
   | `preflight` | Read-only validation of current media, credentials, virtualization support, disk capacity, port availability, GPU placement, private fabric and operator holds. |
   | `install-current-runtime` | Prepare site dependencies and native services on the owned, stopped installation. The launcher then installs its verified rendered files on both nodes. Keep site secrets separate. |
   | `commission-windows-guests` | Provision and enroll the Windows guests assigned to this node with their real applications, unique identities and publisher routes. |
   | `release-install-holds` | Release only holds created by this install, after inference qualification. An operator pause takes precedence. |

4. Extract the outer profile template and set the two sets of node-local absolute paths and hashes, the trusted peer SSH identity, journal location and dashboard URL. Confirm the core can reach the peer with strict host-key checking. Keep keys outside the profile. The example journal path is local to the core.

   ```sh
   unzip -p deploy-swarm-linux.run profiles/fleet.linux.json > site.linux.json
   ./deploy-swarm-linux.run ./site.linux.json --plan
   ./deploy-swarm-linux.run ./site.linux.json
   ```

5. The orchestrator checks both machine IDs and release locks, stages and builds each role, verifies weights, starts both Beam ranks and Muse, provisions and pairs the guests, qualifies local inference and starts the assigned workers. A lock prevents simultaneous installs using the same journal. Completed phases are recorded after success. Retry with the identical profile. If a substep reports a partial or foreign installation, inspect its ownership and receipts before repair. Never remove a production root to clear that diagnostic.
6. Airfoil on the core requires the fleet worker image `swarm-portfolio-worker:20261027`, Docker, Git, a C++ compiler and Python build tools. The installer builds SU2 v8.6.0, verifies the NACA reference files and installs a separate user service. Airfoil publishes a ParaView pressure image through `/airfoil/`. The retired network observer remains available to operators outside the demo lineup.
7. The verifier requires new downloadable content for each of the 30 expected worker identities and matches it to the current project route. Successful receipts are written beside the core journal as `*.publications.json`. Synchronize the hosts’ clocks. Task-specific solver correctness and native desktop interaction require the corresponding workload probes.

## Acceptance and release status

On December 16 isolated OpenCode rehearsals produced new local reports on the original Windows Station and Linux core. Reopening each installation recovered its session and matching report bytes. The test covered one native worker per platform. The fleet check separately requires a new downloaded artifact hash and a responding viewer for each expected worker. A responsive viewer alone cannot establish visual or scientific correctness.

On December 10, 2026, both rehearsal launchers executed a fresh worker turn on the actual Stations. The first Windows turn used GLM-5.3-Flash and produced 548 units. The first Linux turn used Muse and produced 323 units. A packaged relaunch recovered the same session and SHA-256 on both platforms. A second isolated installation on each host produced an independently authored report, 197 units on Windows and 475 on Linux. Chrome verified the visible batch identifier and total in the real project-viewer iframe on both hosts. Both existing fleet overviews also loaded during the rehearsal. The release qualification directory contains the sanitized native-work receipts from the isolated rehearsals.

The current clean launchers include the Windows host enrollment and Linux overlay logic. The isolated tests cover the launchers and rendered payloads. A complete licensed fleet deployment, native agent publications and post-reboot recovery on unused targets remain unqualified. See the [site requirements and acceptance checklist](CLEAN_INSTALL.md).

## Rebuild from source

Run `one-click/Build-Windows.ps1` on Windows to build the AnyCPU .NET executable. From the source tree, run `python3 one-click/build_release.py --windows-exe /path/to/Deploy-Swarm-Windows.exe` to assemble both distributables and their SHA-256 list under `dist/one-click`. The builder packages the launcher files, platform manifest, shared runtime and matching deployment components. The smoke test checks the served HTML and referenced scripts and styles. Verify the resulting SHA-256 values before distributing a new build.

## Fleet wizard and workload ownership

Use the fleet choice (the default) on dedicated targets. Use rehearsal for a disposable single-worker model check. A Windows profile is private to the setup account. A Linux profile is private to its owner. Provider keys and controller passwords belong in those private profiles. The plan prints the model and routing choices.

1. Choose the standard local stack or custom hosted routing. The local stacks are Beam and Muse-Glimmer for Linux and GLM 5.3 Flash for Windows ARM. The default requests an optional NVIDIA Inference Hub key. It uses the hub address configured in the platform media and leaves external inference off until the operator enables it.
2. For custom inference, provide a complete OpenAI-compatible API base URL, a key and one to five exact model IDs. Choose escalation, escalation plus overflow, or provider-first with local fallback. Choose listed priority or spare capacity and set the provider concurrency and token limits to what all listed models support. During enrollment the deployer sends synthetic streaming and non-streaming tool calls to the provider. Only verified routes become eligible. A custom profile enables hosted routing after verification. On Windows the native Switchyard service on loopback port 18113 handles hosted traffic. The existing local router retains port 18111.
3. Choose the OpenShell Controller password. The default is `password`. Change it in the controller UI at `/setup-account` using the current password. Open the controller on port 3000 on the host or through the site's existing authenticated access route. Login and rotation use the controller’s native authentication. The controller uses the OpenShell gateway identities available to its service account. Windows WSL workers and Hyper-V guests keep their native supervisors.
4. Supply the platform-specific site addresses, paths, media checksums and guest resources. Use the current rendered routing and dashboard sources when building media. WSL needs Node, npm and native build tools for the bundled controller, and its existing native Switchyard service for hosted routes. The deployment activates fleets only after enrollment and qualification. The unchanged-workload message is shown during setup.

Agent/Workload customization is not available in this deployment. After deployment leverage your agent to change workloads OR change them manually.

Use [CUSTOMIZE_WORKLOADS.md](CUSTOMIZE_WORKLOADS.md) and the [catalog](WORKLOADS.md) for post-deployment changes. To verify the materialized sources, run `python3 components/assignments/workloads.py windows --check-release .` from the rendered root, substituting `linux` for a Linux release. For Windows, `scientific_inputs` accepts `public` or an absolute WSL directory containing the pinned ESOL and terrain inputs.

## LAN operator access

The clean installer provisions the gateway. For compatibility mode, configure the Station gateway during host enrollment so **Interact with Agent** opens the native session over the LAN. Start the loopback authentication service, set a unique Station password and verify persistent login, logout, TLS, WebSocket and split-view checks in the [LAN operator guide](runtime/components/operator-lan/README.md).
