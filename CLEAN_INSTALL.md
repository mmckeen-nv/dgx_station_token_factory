# Install a new Token Factory fleet

Give the deployment agent the GitHub checkout at the agreed commit, access to the private install media and a dedicated target. It should run the packaged launcher, stop at approval and sign-in prompts and return the acceptance receipts. The repository includes the dashboard, workload sources and provisioning logic. The site supplies licenses, OS media, trusted certificates, model snapshots and access to the shared dependencies.

**Qualification status** — The packages have isolated tests. A complete install and reboot on unused hardware still need qualification. On any live host use only the offline self-tests or the isolated [rehearsal](agent_deploy.md#rehearse-alongside-a-live-fleet). Fleet mode can change drivers, host packages, services and networking.

## Before starting

1. Check the release against a trusted Git commit or an independently obtained digest. Compare the selected file with `dist/one-click/SHA256SUMS`. The launchers are unsigned. Keep profiles, login material, certificates and installation journals outside the checkout and the shared media.
2. Give the installation account read access to the share. Use a read-only mount on the Linux hosts and a read-only UNC path usable by the elevated account on Windows. Mount the share on the **target**, without staging the payload on a laptop. Hosts still need local storage for their applications, guest disks, model files, images and build caches. Internet access is required for upstream packages, containers and public datasets.
3. Reserve a stable LAN IPv4 address for the dashboard. Use `http://<station-ip>:3110` for the profile's `url`. The clean gateway redirects visitors to `https://<station-ip>:24400/`. Supply a private directory containing `server.crt` with the IP subject alternative name and matching `server.key`. Trust the issuing CA on clients. If the system trust store lacks it, supply its PEM to the installer too. Limit access to the demo network. Allow the gateway ports for the native panes, through 24412 on Linux or 24432 on Windows.
4. Choose the standard model and routing settings or use the [routing wizard](agent_deploy.md#fleet-wizard-and-workload-ownership). The default uses local inference. An external API key is optional. Choose a new OpenShell Controller password and a separate operator password of at least 16 characters. The operator password is requested during gateway provisioning. Keep the setup terminal interactive.
5. Use `-Configure` or `--configure` to save a private profile first. Choose **fleet** and accept the clean installation option. Check the plan and then launch with the same profile. A saved profile takes precedence over the wizard. Never reuse a profile from a different Station.

## Windows on Arm

Use an elevated PowerShell session as the intended WSL owner. Provide a GB300 driver with MCDM support, firmware virtualization, Hyper-V and virtual TPM support, a system-wide Python 3.12 installation, Caddy, Cargo and the matching Visual Studio linker and SDK. Make sure the deployment and guest policies permit the reviewed PowerShell scripts. Use an ARM64 WSL release supporting the medium page profile. The wizard can take a pinned WSL MSI.

Extract the **whole** Windows ZIP locally. Use the following inputs for `profiles/clean.windows.json`.

| Setting | Input |
| --- | --- |
| `root`, `distro` | A new local NTFS directory and unused WSL name. Use the standard WSL paths. |
| `wslImage` | Ubuntu 24.04 ARM64 WSL root filesystem tar with systemd and trusted SHA-256. No prebuilt fleet export is required. |
| `windowsIso` | Licensed Windows 11 Pro ARM64 ISO with install.wim and trusted SHA-256. |
| `desktopMedia` | The shared `windows-arm64` folder. The installer checks six desktop assets from `profiles/desktop-media.json`, six CFD inputs from the guest manifest and the pinned noVNC archive. |
| `operatorTls` | The private TLS directory on this Station. |
| `modelPath`, `modelManifestSha256` | A local WSL-readable folder holding the verified RedHatAI/GLM-5.3-Flash-NVFP4 snapshot and the digest of its `weights.json`. Budget for a second copy on WSL ext4. |
| `guests` | Unique VM, switch, computer and worker names. Choose two unused private IPv4 /30 networks. Give each host gateway the first usable address and its guest the second. |

For a trusted flat GLM snapshot, the reference revision is `18d55bfd5a2194887738da73753975c9d3842f46`. If the snapshot has no digest list, verify its origin and contents first and run `python.exe .\model_manifest.py <snapshot-directory>` once. This hashes the index, shards, configuration and tokenizer and prints the manifest digest. Creating a manifest cannot establish the original files' authenticity.

```powershell
.\Deploy-Swarm-Windows.exe -SelfTest
.\Deploy-Swarm-Windows.exe -Configure
.\Deploy-Swarm-Windows.exe -Plan
.\Deploy-Swarm-Windows.exe
```

- The launcher checks media and host ownership, requests MCDM on the GB300 when required and enables Windows features. If a reboot is requested, sign back in and rerun the same launcher. A pending driver mode does not count as active. See [driver checks](agent_deploy.md#check-the-windows-gb300-before-benchmarking).
- It imports a dedicated WSL distribution, requires page order 9, installs the harnesses and science dependencies, verifies the GPU in the pinned vLLM container and checks model hashes. It stages Switchyard, controller, telemetry, dashboard, desktop relays and guest disks.
- Finish first boot and licensing in VMConnect for each new VM. Use the configured computer and local worker names. Sign in to each worker desktop and provide a guest administrator account when PowerShell Direct requests one. The installer stores the credentials for this Windows user and machine. Keep both sessions signed in for native interaction. If the host rejects the virtual TPM, resolve that prerequisite before proceeding.
- Inspect `deployment.json` under the chosen root on failure. If a first turn was submitted already, check the guest before any retry. The installer guards against double submission.

## Linux core and peer

Both hosts need Ubuntu 24.04 ARM64 with Python 3.12, a working NVIDIA driver and Docker runtime with GB300 CDI, working KVM, systemd user sessions, the configured interconnect and package access. Use the same non-root account with Docker and KVM access on both. Check noninteractive sudo on both and verified noninteractive SSH from core to peer. Browser viewers need no SSH credentials.

Mount the same media directory read-only at the same absolute path on both hosts. It should contain `linux-20261112/manifest.json` and its 796 listed files plus the sibling `ttyd-1.7.4` directory with the three files pinned by `profiles/terminal-media.json`. If seeding a different share, run `python3 one-click/shared_media.py <existing-media-directory> --seed <full-kit-payload>` on a trusted writer and supply the terminal files separately. The writer verifies file sizes and hashes before publishing the manifest. A GitHub checkout alone cannot reconstruct the patched binaries.

On the core, from the directory containing the Linux launcher, run the following commands. Set `MEDIA` to the target's mount path first.

```bash
chmod +x deploy-swarm-linux.run
./deploy-swarm-linux.run --self-test
./deploy-swarm-linux.run --verify-media "$MEDIA"
./deploy-swarm-linux.run --configure
./deploy-swarm-linux.run --plan
./deploy-swarm-linux.run
```

For the clean Linux profile, provide the core LAN IPv4 address, peer SSH destination, distinct fabric addresses, per-host interface, HCA, GID index and GB300 CDI selector from `nvidia-ctk cdi list`. Use the UUID form. Supply new absolute roots with writable existing parents, Beam weights on both nodes, Muse-Glimmer weights on the core, a private TLS directory on the core, and the licensed Windows base image path and digest on the peer. Use paths without spaces. Store the journal locally on the core.

The launcher generates site files for both nodes. It verifies the share, installs dependencies, renders the current runtime, provisions Ubuntu VMs and creates six Windows overlays on the peer. It installs the restricted desktop tunnel, controller, model services, workloads, operator gateway and monitoring. It checks the original installation holds before releasing them. A changed hold requires operator review.

### Prepare the Windows guest base for Linux once

Use an existing approved standalone, generalized ARM64 QCOW2 prepared for the Swarm bootstrap, or prepare a new template. Never use a signed-in demonstration disk as the template.

1. In an isolated build environment, create a clean licensed Windows ARM64 template using the target QEMU hardware profile with ARM UEFI, NVMe, virtio networking, TPM and a graphical console. Install the ARM64 virtio network driver, Edge and the compatible Hermes CLI with its managed Python under the audit account's local application data. Leave it free of credentials, project history, running agents and saved inference configuration.
2. Run `./deploy-swarm-linux.run --base-media "$MEDIA" ./guest-preparation` against the checked media. This creates two PowerShell files from the pinned release guard and the new seed loader. Transfer both into the disposable template using trusted media.
3. In the template only, review and run `.\Prepare.ps1` in elevated PowerShell to check prerequisites. On a disposable, fully decrypted template suitable for generalization, run `.\Prepare.ps1 -Generalize`. It installs the takeover guard and startup hook and runs Sysprep, which shuts the guest down. Confirm completion before capturing the image. Keep the template private.
4. Use a standalone QCOW2 with no backing file. Check it with `qemu-img info --output=json` and compute its SHA-256 after shutdown. The installer creates individual guest identities, seed media, writable disks and TPM state. The installed guests depend on the immutable base remaining in place.

## Acceptance

A plan or service health check alone is insufficient. Inspect the Linux journal's sibling `.publications.json` or the Windows WSL report at `/srv/tokenfactory/state/installation-publications.json`. Each expected publisher must produce new downloadable work. Windows also checks native desktop receipts for a reopened and measured FreeCAD document and distinct baseline and candidate CFD results. Test the login and split panes from another LAN browser. Verify that interactions, results and telemetry recover after an approved reboot before declaring a new site qualified.

On failure, preserve the journal, release, site profile, guest identities and logs. Fix the first failing prerequisite and rerun the same launch command. Stop on an identity conflict, damaged media, unexpected hold or partial unowned installation. Keep secrets and any generated runtime files out of Git.
