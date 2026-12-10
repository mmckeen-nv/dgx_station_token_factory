# Constellation and worker runtime

The Linux core serves the constellation with Node. Windows serves the same fleet experience with a Python adapter in WSL and connects to the AEC and CFD guest desktops. The public app, its backend, artifact catalog, session viewers, worker tools, task briefs, inference launch configuration and the Grafana dashboards live in this directory. Use the per-platform manifest to assemble the paths the services expect.

| Source | Contents |
| --- | --- |
| `shared/work` | Source that is byte-identical across the releases, including shared graphics, viewers and engineering tools. |
| `linux/work` | Linux dashboard, catalog, controller adapters, routing, sandbox and VM worker code. |
| `windows/work`, `windows/srv`, `windows/opt` | Windows dashboard frontend, WSL backend, worker supervisor and broker, local inference setup, retention and systemd units. |
| `components/assignments`, `components/labs` | Worker assignments and engineering tools, including the Isaac policy visualizer and training interface. |
| `components/guests` | Windows host and Hyper-V pilot tools for FreeCAD, ParaView, Hermes Desktop, observation and remote interaction. |
| `components/monitoring`, `components/linux-kit` | Grafana, Prometheus and exporter source, and Linux base-kit tooling. |

## Stage a release

Run the materializer with Python 3.9 or newer. For a site installation, generate the list of required settings, fill it locally and render into a fresh private directory. Set the roots to the **final paths on the target**. Keep the private profile and rendered files outside this checkout. Template values are substituted into shell scripts, URLs and configuration files. The materializer validates their format and records SHA-256 for every rendered file in `release.json`. The site profile accepts deployment settings. Supply actual passwords and tokens to the services through protected host files or credential stores.

```sh
umask 077
python3 runtime/materialize.py linux --list-settings > "$HOME/site.runtime.json"
# Fill the generated site settings using the intended host and guest configuration.
python3 runtime/materialize.py linux "$HOME/site-release" --site "$HOME/site.runtime.json"
```

Select `windows` to render the Windows/WSL sources. Its `work` tree is installed in the render at `srv/source/snapshot/work`. The `srv`, `opt` and `components` directories are separate. Use a site-specific install root on each host. Rendering alone neither starts the swarm nor proves that it can publish.

## Check the real dashboard in isolation

These checks require Node and npm on Linux, and Python with Pillow in Windows WSL. The host uses its normal dashboard request handler. The test verifies the HTML and every top-level script and stylesheet, starts on loopback at a temporary port, then terminates its own process. It works with an empty catalog. Fleet acceptance additionally requires fresh worker evidence.

```sh
./dist/one-click/deploy-swarm-linux.run --stage-runtime "$HOME/constellation-ui-test" --isolated
(cd "$HOME/constellation-ui-test/work/sphere-dashboard" && npm ci --ignore-scripts)
python3 runtime/check_dashboard.py linux "$HOME/constellation-ui-test"
```

From the extracted Windows launcher directory, pass the installed WSL distro name to `-Distro`. Supply a fresh WSL path as the destination.

```powershell
.\Deploy-Swarm-Windows.exe -StageRuntime /tmp/constellation-ui-test -Distro $Distro -Isolated
wsl -d $Distro --exec python3 /path/to/checkout/runtime/check_dashboard.py windows /tmp/constellation-ui-test
```

To exercise the MicroDuck interaction on an operating fleet, install Playwright and Chromium in your test environment. Run `node one-click/checks/microduck-return.cjs "$CONSTELLATION_URL"` from the checkout. The check opens the live project, waits for scene traffic, returns three times and checks the overview controls and connection cleanup. Use the existing authenticated interaction route for your deployment.

## Site media and deployment boundaries

The repository includes application source. A full deployment also needs the locked GPU libraries, agent harnesses, operating systems, native software installers, model checkpoints, licensed reference projects and workload inputs. Each platform's agent deployment runbook describes the media and host enrollment contract. Linux fleet mode currently requires the locked essentials kit and its dependency mirror plus the site overlay. Windows fleet mode currently requires generalized guest/WSL media and a site enrollment adapter. The pilot scripts implement individual steps and require site credentials and matching media. Do not use an active worker disk as a generalized image.

Supply real input data and use the native publisher to generate the first output. A copied catalog, policy, solver result or screenshot cannot qualify a new worker. Preserve the existing upstream license and attribution notices when distributing dependencies.

The Windows project check opens the Airfoil split view and exercises the Fusion comparison controls. Run `node one-click/checks/windows-project-views.cjs "$CONSTELLATION_URL"` with Chromium and Playwright installed. For an authenticated LAN run, supply the client certificate and private key with `OPERATOR_CERT` and `OPERATOR_KEY`, and set `NODE_EXTRA_CA_CERTS` to the Station’s public TLS certificate. The Urban 6G Radio Lab uses OpenCode. The AEC and CFD panes use the native guest desktops. See the [LAN operator setup and enrollment guide](components/operator-lan/README.md).
