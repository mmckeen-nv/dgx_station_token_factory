"""Only expose the auxiliary comparison when its inputs exist in this job."""
import json
from pathlib import Path


def has_comparison(job):
    def local_file(name):
        if not isinstance(name,str) or not name:
            return False
        path=Path(name)
        if path.is_absolute() or '..' in path.parts:
            return False
        target=job/path
        return target.is_file() and target.resolve().is_relative_to(job.resolve())
    required=['experiment.json','sha256.js','vendor/three.module.js',
              'vendor/OrbitControls.js','vendor/BufferGeometryUtils.js']
    if not all(map(local_file,required)):
        return False
    try:
        experiment=json.loads((job/'experiment.json').read_bytes())
        paths=[experiment['city'],experiment['baseline']]
        paths.extend(experiment[k] for k in ('candidate','candidate_city_file') if experiment.get(k))
        return all(map(local_file,paths))
    except (KeyError,TypeError,ValueError,OSError):
        return False


def navigation(available):
    if available:
        return '<a id="ray-view" href="../ray-paths.html">Original 3D ray-path study ↗</a>'
    return '<button id="inspectRays" type="button">Inspect receiver rays</button>'
