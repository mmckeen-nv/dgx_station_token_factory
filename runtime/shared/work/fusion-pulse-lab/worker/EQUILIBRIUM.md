# CPU equilibrium experiments

FreeGS 0.8.2 solves the axisymmetric Grad–Shafranov force-balance equation. Six idealized poloidal-field coils are adjusted to requested X-point and midplane constraints. Chamber size, elongation, triangularity, toroidal field, plasma current and axis pressure are experimental controls. They are not independent guarantees of an achievable engineering design: failed equilibria are rejected. This model does not cover stellarators or arbitrary non-axisymmetric chambers.

Each solve proceeds on 65×65 then 129×129 meshes. Acceptance requires relative flux iteration change <1e-6, normalized interior finite-difference GS residual <3%, and coarse/fine poloidal flux-span difference <5%. These are screening thresholds, not experimental validation. Records include actual magnetic axis, all solved coils/currents, field grid, flux surfaces, input settings, G-EQDSK bytes and SHA256. Coils have no engineering current/force limit model; no claim of buildability is supported.

FreeGS uses Br=-psi_Z/R and Bz=psi_R/R, with positive-current flux decreasing outward: COCOS7. TORAX converts to COCOS11 explicitly. The adapter preserves geometry-derived current and psi rather than replacing them with analytic current. The FreeGS writer's endpoint-excluding profile sampling is corrected to the G-EQDSK endpoint-including convention. A finite exterior pressure reference of 6408.706536 Pa is added uniformly, leaving pressure gradients and GS force balance unchanged. Initial pure D/T at fixed ne=1e20 m^-3 uses Ti=Te=p/(2 ne kB), with temperatures in keV. The prescribed core-edge bath is at least 0.2 keV. This is not an edge/SOL solution.

TORAX evolves heat on the frozen solved equilibrium, using the inner 95% of normalized poloidal flux to avoid separatrix singularities. Initial thermal profiles follow the equilibrium pressure. Later relative pressure-profile drift is retained and displayed. Current/pressure shapes, transport and plant assumptions remain prescribed. No time-dependent equilibrium recoupling or MHD stability analysis exists. **A favorable net-MWh result cannot authorize the sustained-reactor success claim or 600 s proof gate in this version.** It is an exploratory design/transport comparison only.

The animated cutaways use solved closed-flux contours. TORAX temperature maps to surfaces using toroidal flux obtained from integrating q. Magnetic lines integrate the exported Br/Bz/Bphi. Collisionless deuterium probes use the same grid and a Boris pusher. They stop at the modeled closed-flux-domain boundary; this is not a wall strike. The surrounding shell is a presentation of the solved plasma envelope, not an engineered vessel. Three probes cannot determine confinement time, plasma losses, erosion or stability.

Existing divertor thermal and electrical estimates remain reduced scenario models: prescribed footprint, material/cooling constants and conversion/site-load assumptions. No equilibrium-derived SOL exhaust or engineering-qualified wall response is claimed.

## Reproduce

Keep FreeGS separate from TORAX because FreeGS 0.8.2 is incompatible with the installed NumPy 2 scalar behavior. Create `runtime/equilibrium-env` using Python 3.12; install `runtime/equilibrium-requirements.txt` from the bundled equilibrium wheelhouse. The wheel manifest records SHA256. Run with OPENBLAS_NUM_THREADS=1, OMP_NUM_THREADS=1 and at most two affinity cores. `worker/equilibrium.py controls.json output-directory` performs both meshes. `worker/equilibrium_bridge.py` normalizes the exported geometry into a path-independent config. No GPU is used.

References: https://freegs.readthedocs.io/en/stable/ ; https://torax.readthedocs.io/en/v2.0.0/configuration/geometry.html ; https://freeqdsk.readthedocs.io/en/latest/geqdsk.html
