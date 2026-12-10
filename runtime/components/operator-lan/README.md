# Operate a Station from a LAN browser

Open the Station’s fleet overview on port 3110. **Interact with Agent** opens the HTTPS operator view on the same Station, with the native session on the left and the current project on the right. Operators can bookmark the HTTPS overview directly. A browser with an enrolled identity can use either Station without an SSH tunnel. A new viewer can browse the public fleet overview. Enroll them as an operator only if they should also have terminal and VM keyboard access.

## Configure a Station

Run the gateway on the Windows host or Linux core that can already reach the demo’s local dashboard and native bridges. Set `STATION_IP` to its LAN IPv4 address. Use Caddy 2.11.9 or a compatible version. Select the build for the host OS and CPU and verify the release digest. Keep the following private enrollment directory outside the repository.

1. On a trusted enrollment machine with OpenSSL 3, run `sh issue-identity.sh "$ENROLLMENT" client presenter-mac`. For each Station, run `sh issue-identity.sh "$ENROLLMENT" server "$STATION_IP"`. Site-issued server certificates with an IP subject alternative name also work.
2. Put `server.crt`, `server.key`, and the **public** `client-ca.crt` in the gateway service’s private working directory. Keep `client-ca.key` on the enrollment machine. Use a dedicated unprivileged service account and restrict access to its server key.
3. Run `python3 gateway.py linux "$STATION_IP" --output Caddyfile` for the Linux core. For Windows, run `python3 gateway.py windows "$STATION_IP" --roster roster.json --output Caddyfile` using the deployed WSL supervisor’s roster in its original order. Copy the generated file to the service directory. Windows must reach the WSL bridges and the two native guest consoles via host loopback.
4. From that directory run `caddy validate --config Caddyfile --adapter caddyfile` and then `caddy run --config Caddyfile --adapter caddyfile` as a persistent service. Use a Linux user systemd service or a Windows startup scheduled task with the same working directory. Allow incoming TCP only on the chosen LAN interface for the intended client subnet or operator addresses. Windows uses ports 24400 through 24432 for the stock roster. Linux uses 24400 through 24405 and 24407 through 24412. Each native UI has its own web origin. The passive Linux observer has a project view only.
5. The default HTTPS dashboard port is 24400. For an alternate base use `--port` and set `<meta name="operator-port" content="PORT">` in the dashboard HTML. Publish the accompanying sphere.js alongside the gateway.

## Enroll another viewer

1. Issue a distinct identity using `sh issue-identity.sh "$ENROLLMENT" client NAME`. The client identity lasts 90 days. Transfer its `operator.p12` privately to the intended operator and deliver the import password separately. Each Station using the same client issuer accepts that identity.
2. On macOS, import the PKCS#12 into the **login** keychain. Import and trust the exact public **server certificate** for each Station’s IP under SSL. For a site-issued certificate, use the site’s existing trust chain. Approve the browser’s access to the client identity if macOS asks. Other managed browsers can use their platform certificate store. When prompted by the browser, select the issued operator identity.
3. Open the HTTPS Station dashboard. Open a worker, choose **Interact with Agent**, and confirm the native session and current project appear in the same dialog. Exercise a terminal WebSocket and a guest desktop control connection. A client without an enrolled certificate must fail the TLS handshake. A worker in cooldown may show its native waiting screen.
4. Renew identities before expiry and replace the server certificate before its 180-day demo lifetime ends. To invalidate all demo identities, rotate the configured client issuer on the gateways. Restrict access to the enrollment machine and private identity files.
