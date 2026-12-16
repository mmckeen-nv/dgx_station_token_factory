#!/usr/bin/env bash
# Run once on the core, as the user who owns the dashboard and fleet.
set -euo pipefail
cd "$(dirname "$0")"
lab="$PWD"
mkdir -p reference build
python3 - <<'PY'
import hashlib, json, urllib.request
from pathlib import Path
for name, spec in json.loads(Path('tools/media-manifest.json').read_text()).items():
    if not name.endswith(('.su2','.cfg')):
        continue
    dest=Path('reference')/name
    valid=lambda data: len(data)==spec['bytes'] and hashlib.sha256(data).hexdigest()==spec['sha256']
    if dest.exists() and valid(dest.read_bytes()):
        continue
    with urllib.request.urlopen(spec['url'],timeout=120) as source:
        data=source.read(spec['bytes']+1)
    if not valid(data):
        raise ValueError('Incorrect SU2 reference input '+name)
    dest.write_bytes(data)
PY
docker build -t swarm/airfoil-cpu:pv - < Dockerfile
if [ ! -d build/su2/.git ]; then
  git clone --depth=1 -b v8.6.0 https://github.com/su2code/SU2.git build/su2
fi
cd build/su2
test "$(git rev-parse HEAD)" = 7048fd35f56d4bf52e586429d6746a36a10255f8
git submodule update --init --depth 1 externals/{meson,ninja,eigen,mel}
export PATH="$PWD/externals/ninja:$PATH"
if [ ! -x externals/ninja/ninja ]; then
  (cd externals/ninja && nice -n 10 python3 configure.py --bootstrap >../../../ninja.log 2>&1)
fi
python3 -c 'import sys;sys.path.insert(1,"meson_scripts");import preconfigure as p,inspect; p.run(**{k:False for k in inspect.signature(p.run).parameters})'
python3 externals/meson/meson.py setup out -Dwith-omp=true -Dwith-mpi=disabled -Denable-cgns=false -Denable-tecio=false -Denable-tests=false --buildtype=release >../config.log 2>&1
nice -n 10 ninja -C out -j14 SU2_CFD/src/SU2_CFD >../compile.log 2>&1
tail -4 ../compile.log
install -m755 out/SU2_CFD/src/SU2_CFD "$lab/tools/"
cd "$lab"
docker run --rm --network none --cap-drop ALL -v "$lab/tools:/lab:ro" --entrypoint /bin/sh swarm/airfoil-cpu:pv -ec 'command -v hermes; command -v pvpython; ! ldd /lab/SU2_CFD | grep "not found"'
mkdir -p "$HOME/.config/systemd/user"
sed "s|%h/work/airfoil-lab|$lab|g" airfoil.service > "$HOME/.config/systemd/user/airfoil.service"
systemctl --user daemon-reload
