"""Write a Caddy configuration for password-authenticated LAN agent viewers."""
import argparse
import ipaddress
import json
from pathlib import Path


def routes(platform, roster):
    if platform == "windows":
        for i, row in enumerate(roster, 1):
            worker = row["id"]
            if worker == "ubuntu-01":
                yield worker, i, 39109, "/interact?view=hermes"
            else:
                yield worker, i, 24200 + i, "/__enter"
        yield "cfd-01", len(roster) + 1, 39119, "/interact?view=hermes"
        yield "microduck-project", len(roster) + 2, 41088, "/"
    else:
        for family, offset, upstream, count in (("ubuntu", 0, 44200, 5), ("windows", 6, 44300, 6)):
            for i in range(1, count + 1):
                yield f"{family}-{i:02}", offset + i, upstream + i, "/__enter"


def build(args):
    host = str(ipaddress.IPv4Address(args.address))
    base = args.port
    front = f"https://{host}:{base}"
    roster = json.loads(args.roster.read_text()) if args.roster else []
    if args.platform == "windows" and not roster:
        raise ValueError("Supply the Windows supervisor roster in its original order")
    mapping = list(routes(args.platform, roster))
    if (len({r[0] for r in mapping}) != len(mapping) or not 1024 <= base <= 65000
            or base <= 24399 <= base + len(mapping) + 1):
        raise ValueError("Invalid roster or port range")
    manifest = {worker: {"port": base + offset, "path": path} for worker, offset, _, path in mapping}
    escaped_host = host.replace(".", "[.]")
    # IP-literal clients omit SNI. Restrict the Host and authorize each listener.
    blocks = ["{\n admin off\n auto_https disable_redirects\n servers {\n  protocols h1 h2\n  strict_sni_host insecure_off\n }\n}"]
    if getattr(args, "redirect_overview", False):
        # Never forward plain HTTP to a privileged loopback listener.
        blocks.append(f"http://{host}:3110 {{\n bind {host}\n redir {front}/ 302\n}}")
    for offset, upstream in [(0, 3110)] + [(r[1], r[2]) for r in mapping]:
        origin = f"https://{host}:{base + offset}"
        # The backend is selected by this listener, never by a client-supplied URL.
        internal = f"127.0.0.1:{upstream}"
        lines = [f"https://:{base + offset} {{", f" bind {host}",
                 " tls server.crt server.key", " route {", f"  @badHost not host {host}", "  respond @badHost 421"]
        if not offset:
            lines += ["  @account path /__operator/login /__operator/logout /__operator/session",
                      "  reverse_proxy @account 127.0.0.1:24399 {",
                      "   header_up X-Operator-IP {remote_host}", "  }"]
        lines += ["  forward_auth 127.0.0.1:24399 {", "   uri /verify" if offset else "   uri /verify-publication", "  }",
                  *([] if offset else ['  uri path_regexp ^/api/lab-view/([a-f0-9]{64})/_scope/[a-f0-9]{64}/ /api/lab-view/$1/']),
                  # Strip the credential before proxying any dashboard, terminal or socket.
                  '  request_header Cookie "(^|;[ ]*)__Host-TFOperator=[^;]*" ""']
        if offset == 0:
            lines += ["  @manifest path /operator-lan.json", "  header @manifest Content-Type application/json",
                      "  header @manifest Cache-Control no-store", "  respond @manifest `" +
                      json.dumps(manifest, separators=(",", ":")) + "` 200"]
        # Browser credentials cannot authorize a request made by a foreign document.
        lines += ["  @foreign {", "   header Origin *", f"   not header Origin {origin}", "  }"]
        if offset:
            lines += ["  respond @foreign 403",
                      "  @foreignSite header Sec-Fetch-Site cross-site", "  respond @foreignSite 403",
                      "  @sibling {", "   header Sec-Fetch-Site same-site", f"   not header Referer {front}/",
                      "  }", "  respond @sibling 403"]
            lines += ["  @entry path /__enter", "  header @entry {", "   Referrer-Policy origin", "   defer", "  }"]
        lines += ["  @badWrite {", "   not method GET HEAD OPTIONS", f"   not header Origin {origin}",
                  "  }", "  respond @badWrite 403", "  @badSocket {", "   header Upgrade websocket", f"   not header Origin {origin}",
                  "  }", "  respond @badSocket 403",
                  f"  @own header Origin {origin}", f"  request_header @own Origin http://{internal}",
                  f"  reverse_proxy {internal} {{", f"   header_up Host {internal}",
                  "   header_down Location ^http://(?:127[.]0[.]0[.]1|localhost)(?::[0-9]+)?(/.*)$ $1"]
        if offset and args.platform == "linux":
            # Only replace the guest entry page during normal session rollover.
            # All other responses (including API failures) retain their status.
            lines += ["   @handoff status 503", "   handle_response @handoff {",
                      "    @enterOnly path /__enter",
                      "    header @enterOnly Content-Type text/html",
                      "    header @enterOnly Cache-Control no-store",
                      f'    header @enterOnly Content-Security-Policy "default-src \'none\'; style-src \'unsafe-inline\'; frame-ancestors {front}"',
                      """    respond @enterOnly `<!doctype html><html lang="en"><meta charset="utf-8"><meta name="color-scheme" content="dark"><meta http-equiv="refresh" content="3"><title>Between runs</title><body style="margin:0;background:#0c151f;color:#dbe9f7;display:grid;place-items:center;height:100dvh;text-align:center;font:15px system-ui"><main>Connecting to Hermes<p style="color:#9ab3cb">The agent pane retries automatically.</p></main></body></html>` 503""",
                      "    @otherRequest not path /__enter",
                      "    copy_response @otherRequest", "   }"]
        if not offset and args.platform == "windows":
            lines += ["   import operator-proof.caddy"]
        if not offset:
            lines += [f'   header_down Content-Security-Policy "http://(?:localhost|127[.]0[.]0[.]1|{escaped_host}):(?:3110|{base})/" "{front}/"']
        if offset:
            lines += ["   header_down -X-Frame-Options",
                      f'   header_down Content-Security-Policy "(?i)frame-ancestors[^;]*" "frame-ancestors \'self\' {front}"',
                      f'   header_down +Content-Security-Policy "frame-ancestors {front}"']
        lines += ["  }", " }", "}"]
        blocks.append("\n".join(lines))
    if args.platform == "windows":
        import secrets
        proof = args.output.parent / "operator-proof.caddy"
        if not proof.exists():
            with proof.open("x") as f:
                f.write("header_up X-Station-Operator " + secrets.token_hex(32) + "\n")
            proof.chmod(0o600)
    args.output.write_text("\n\n".join(blocks) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("platform", choices=["windows", "linux"])
    parser.add_argument("address", help="Station LAN IPv4 address")
    parser.add_argument("--redirect-overview", action="store_true")
    parser.add_argument("--port", type=int, default=24400)
    parser.add_argument("--roster", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    build(parser.parse_args())
