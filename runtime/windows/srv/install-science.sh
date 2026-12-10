#!/bin/bash
set -euo pipefail
__DGX_OPT_ROOT__/cpu-venv/bin/pip install rdkit skyfield sgp4 jax torax freegs > /var/log/tokenfactory-science.log 2>&1
curl -fLsS https://micro.mamba.pm/api/micromamba/linux-aarch64/latest -o /tmp/tf-micromamba.tar.bz2
mkdir -p __DGX_OPT_ROOT__/mamba
tar -xjf /tmp/tf-micromamba.tar.bz2 -C __DGX_OPT_ROOT__/mamba bin/micromamba
MAMBA_ROOT_PREFIX=__DGX_OPT_ROOT__/mamba __DGX_OPT_ROOT__/mamba/bin/micromamba create -y -p __DGX_OPT_ROOT__/cad -c conda-forge freecad > /var/log/tokenfactory-freecad.log 2>&1
