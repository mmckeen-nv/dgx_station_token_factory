"""Bound published Windows tooling mesh history while keeping worker files intact."""
import json
import re
from pathlib import Path

MESH = re.compile(r"phone_case_tooling_v(\d+)_(part|core|cavity)\.stl\Z", re.I)
REFERENCE = re.compile(r"(?<![\w-])phone_case_tooling_v(\d+)_(?:part|core|cavity)\.stl\b", re.I)
COMPONENTS = {"part", "core", "cavity"}


def superseded_mesh_paths(worker, task, root):
    """Return relative paths to skip on this scan. Only full older triplets qualify."""
    if (worker, task) != ("windows-05", "job-000000"):
        return set()
    root = Path(root)
    folder = root / "freecad"
    studio = root / "manufacturing-studio"
    if not folder.is_dir() or folder.is_symlink() or not studio.is_dir() or studio.is_symlink():
        return set()
    try:
        versions = {}
        for mesh in folder.iterdir():
            match = MESH.fullmatch(mesh.name)
            if match and mesh.is_file() and not mesh.is_symlink() and mesh.stat().st_size > 0:
                versions.setdefault(int(match[1]), {})[match[2].lower()] = mesh.relative_to(root).as_posix()

        complete = sorted((v for v, paths in versions.items() if set(paths) == COMPONENTS), reverse=True)
        if len(complete) <= 3:
            return set()
        # Derive protection from the worker manifest and the actual studio data,
        # including alternate model lists and any version explicitly linked by HTML.
        manifest = root / "artifact-manifest.json"
        model_list = studio / "models.json"
        if not manifest.is_file() or not model_list.is_file() or manifest.is_symlink() or model_list.is_symlink():
            return set()
        paths = [manifest, model_list]
        config = json.loads(manifest.read_text(encoding="utf-8-sig"))
        entry = config.get("entrypoint")
        if entry:
            landing = root / entry
            if landing.is_symlink() or not landing.resolve().is_relative_to(root.resolve()) or not landing.is_file():
                return set()
            paths.append(landing)
        for path in studio.rglob("*"):
            if path.is_file() and path.suffix.lower() in {".html", ".json", ".js", ".mjs"}:
                paths.append(path)
        protected = set(complete[:3])
        for path in set(paths):
            if path.is_symlink() or not path.resolve().is_relative_to(root.resolve()) or path.stat().st_size > 8*1024*1024:
                return set()
            text = path.read_text(encoding="utf-8-sig")
            if path.suffix.lower() == ".json":
                json.loads(text)
            protected.update(int(m[1]) for m in REFERENCE.finditer(text))
        return {name for v in complete if v not in protected for name in versions[v].values()}
    except (OSError, ValueError, AttributeError, TypeError):
        # Interrupted publication: protect everything until a stable scan.
        return set()


def unindex_superseded(db, worker, task, paths):
    """Run inside the caller's write transaction; normal catalog GC owns object cleanup."""
    if (worker, task) != ("windows-05", "job-000000"):
        return
    db.executemany(
        "DELETE FROM current_artifacts WHERE worker=? AND task=? AND path=?",
        ((worker, task, name) for name in paths
         if Path(name).parent == Path("freecad") and MESH.fullmatch(Path(name).name)),
    )
