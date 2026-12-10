#!/bin/bash
set -eu
s=__DGX_OPT_ROOT__/staging/glm53-mtp
rm -f "$s/starting" /etc/systemd/system/tokenfactory-workers.service.d/70-glm53-startup.conf
systemctl daemon-reload
if [ -f "$s/workers-previously-active" ] && [ ! -f __DGX_SERVICE_ROOT__/state/PAUSE ]; then
 systemctl start --no-block tokenfactory-workers
fi
