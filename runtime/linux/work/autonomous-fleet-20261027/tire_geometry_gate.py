"""Compare shape, independent of STL header, normal, face order or serialization."""
import hashlib
import math
import struct
from pathlib import Path


def shape_digest(path):
    # Round to a micrometre in this worker's millimetre coordinate system.
    def point(values):
        if len(values) != 3 or not all(math.isfinite(v) for v in values):
            raise ValueError("Invalid STL vertex")
        return tuple(round(v * 1000) for v in values)

    size = path.stat().st_size
    if not 0 < size <= 128 * 1024 ** 2:
        raise ValueError("Missing or oversized tire mesh")
    with path.open("rb") as mesh:
        head = mesh.read(84)
        faces = int.from_bytes(head[80:84], "little")
        points = set()
        if faces and size == 84 + 50 * faces:
            for _ in range(faces):
                face = struct.unpack("<12fH", mesh.read(50))
                points.update(point(face[i:i + 3]) for i in (3, 6, 9))
        else:
            mesh.seek(0)
            for line in mesh:
                fields = line.split()
                if fields[:1] == [b"vertex"]:
                    points.add(point(tuple(map(float, fields[1:]))))
    if len(points) < 4:
        raise ValueError("No three-dimensional tire mesh")
    digest = hashlib.sha256()
    for vertex in sorted(points):
        digest.update(struct.pack("<3q", *vertex))
    return digest.hexdigest()


def verify_successor(root, task, previous, safe):
    current = shape_digest(safe(root, "design-review/tire.stl"))
    old = previous.get("receipt", {}).get("tire_shape_sha256")
    last = previous.get("task", "")
    if not old and last.startswith("job-") and last[4:].isdigit() and last != task:
        prior = root.parent / last
        if prior.exists():
            old = shape_digest(safe(prior, "design-review/tire.stl"))
    if old == current:
        raise FileNotFoundError(
            "Milestone incomplete: tire mesh matches the previous accepted geometry. "
            "Review the previous result, save your own changed CAD and rerun its mechanics."
        )
    return current
