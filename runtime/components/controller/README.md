# OpenShell Controller

Both launchers ship a source archive of the MIT-licensed OpenShell Controller pinned to commit `fa3d5d0a8f392aa8673e91e1d29acb15ede537fa`. It includes the Next.js application, terminal server, authentication and account rotation routes, and npm lockfile. [Upstream source](https://github.com/mmckeen-nv/openshell_controller/tree/fa3d5d0a8f392aa8673e91e1d29acb15ede537fa)

The distribution omits site-specific example addresses. The sandbox proxy origin can be supplied through `OPENSHELL_SANDBOX_PROXY_ORIGIN`. The server recognizes JSON-quoted passwords written by the account management UI. Linux uses the installation kit’s integrated controller when available. Windows runs the controller in WSL as an unprivileged service. The host image supplies Node, npm and native build tools. Use the controller with the gateway identities enrolled for the site. WSL workers and Hyper-V guests retain their own supervisors.
