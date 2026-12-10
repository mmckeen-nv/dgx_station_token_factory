# DGX Station Token Factory

One-click deployment launchers for a Windows ARM DGX Station and a two-Station Linux swarm. Each launcher can run an isolated commissioning task using local inference, publish the native agent’s result and open it in the constellation project viewer.

| Platform | Package | Start |
| --- | --- | --- |
| Windows ARM | [Windows launcher ZIP](dist/one-click/Deploy-Swarm-Windows.zip) | Extract the folder and open `Deploy-Swarm-Windows.exe`. |
| Linux ARM64 | [Linux launcher](dist/one-click/deploy-swarm-linux.run) | On the core Station, run `chmod +x deploy-swarm-linux.run` and then `./deploy-swarm-linux.run`. |

Follow the [deployment guide](agent_deploy.md) to select a site profile, supply the required media and verify fresh publications. The [checksums](dist/one-click/SHA256SUMS) cover the two packaged launchers. Build scripts and profile templates are in [one-click](one-click/).

Isolated rehearsals ran on both platforms using their existing inference services. Each produced a fresh worker-authored report visible in the project viewer. The [qualification receipts](dist/one-click/qualification/) record the input quantities, model, completed tools and artifact digest. Full-fleet installation on clean hardware still requires qualification and separately supplied platform media.
