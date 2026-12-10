"""Read-only presentation of the local MicroDuck trainer's current run."""
import hashlib
import json
import math
import re
import time
import urllib.parse
from functools import lru_cache
from pathlib import Path

ROOT = Path("__DGX_SERVICE_ROOT__/microduck")
PAGE = Path(__file__).with_name("microduck.html")
JOB_ID = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}")
MEDIA_TYPES = {".mp4": "video/mp4", ".webm": "video/webm", ".gif": "image/gif"}
SCALARS = ("iteration", "iterations", "envs", "steps", "mean_reward", "started_at", "updated_at")
EVALUATION_METRICS = ("simulated_seconds", "commanded_speed_mps", "forward_distance_m", "mean_forward_speed_mps")


def read_current():
    try:
        data = json.loads((ROOT / "current.json").read_text())
    except (OSError, ValueError):
        return {"state": "waiting"}, None
    if not isinstance(data, dict):
        return {"state": "waiting"}, None
    row = {k: data[k][:300] for k in ("job", "state", "task", "checkpoint", "gpu", "reason", "error")
           if isinstance(data.get(k), str)}
    row["paused"] = data.get("paused") is True
    for key in SCALARS:
        v = data.get(key)
        if type(v) in (int, float) and math.isfinite(v):
            row[key] = v
    row["state"] = row.get("state") or "waiting"
    job = row.get("job", "")
    if not JOB_ID.fullmatch(job):
        return row, None
    directory = ROOT / "jobs" / job
    if directory.resolve().parent != (ROOT / "jobs").resolve():
        return row, None
    rollout = data.get("rollout")
    if isinstance(rollout, dict):
        checkpoint = rollout.get("checkpoint")
        replay = recorded_policy(directory, checkpoint, rollout.get("file"))
        source = "current"
    else:
        parent = Path(data.get("parent") or "") if isinstance(data.get("parent"), str) else None
        if not parent or parent.is_absolute() or len(parent.parts) < 3 or not JOB_ID.fullmatch(parent.parts[0]):
            return row, None
        origin = ROOT / "jobs" / parent.parts[0]
        target = ROOT / "jobs" / parent
        if (origin.resolve().parent != (ROOT / "jobs").resolve()
                or not target.resolve().is_relative_to(origin.resolve()) or ".." in parent.parts):
            return row, None
        replay = recorded_policy(origin, target.name, "rollout.mp4", target)
        source = "starting"
    if not replay:
        return row, None
    asset, evaluation = replay
    row["replay"] = {"url": f"/microduck/{job}/rollout?v={asset.stat().st_mtime_ns}",
                     "checkpoint": evaluation["checkpoint"], "type": MEDIA_TYPES[asset.suffix.lower()],
                     "job": asset.parent.name, "source": source}
    row["evaluation"] = {k: evaluation[k] for k in EVALUATION_METRICS
                         if type(evaluation.get(k)) in (int, float) and math.isfinite(evaluation[k])}
    if type(evaluation.get("episode_ended")) is bool:
        row["evaluation"]["episode_ended"] = evaluation["episode_ended"]
    reasons = evaluation.get("termination")
    if isinstance(reasons, list):
        row["evaluation"]["termination"] = [v[:64] for v in reasons[:10] if isinstance(v, str)]
    return row, asset


@lru_cache(maxsize=16)
def checkpoint_hash(path, modified, size):
    with path.open("rb") as handle:
        digest = hashlib.sha256()
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def recorded_policy(directory, checkpoint, name, actual_checkpoint=None):
    if not isinstance(checkpoint, str) or not re.fullmatch(r"model_\d+\.pt", checkpoint):
        return None
    if not isinstance(name, str) or Path(name).name != name or Path(name).suffix.lower() not in MEDIA_TYPES:
        return None
    asset = directory / name
    receipt = directory / "evaluation.json"
    if any(p.resolve().parent != directory.resolve() for p in (asset, receipt)):
        return None
    try:
        evaluation = json.loads(receipt.read_text())
        if (not isinstance(evaluation, dict) or evaluation.get("checkpoint") != checkpoint
                or evaluation.get("video") != name or not asset.is_file() or not asset.stat().st_size):
            return None
        if actual_checkpoint is None:
            matches = list(directory.glob("logs/rsl_rl/*/*/" + checkpoint))
            if len(matches) != 1:
                return None
            actual_checkpoint = matches[0]
        if not actual_checkpoint.resolve().is_relative_to(directory.resolve()):
            return None
        stat = actual_checkpoint.stat()
        if checkpoint_hash(actual_checkpoint, stat.st_mtime_ns, stat.st_size) != evaluation.get("checkpoint_sha256"):
            return None
        return asset, evaluation
    except (OSError, ValueError):
        return None


def send_media(handler, path):
    with path.open("rb") as media:
        media.seek(0, 2)
        length = media.tell()
        start, end, code = 0, length - 1, 200
        requested = handler.headers.get("Range")
        if requested:
            parts = re.fullmatch(r"bytes=(\d{0,19})-(\d{0,19})", requested.strip())
            if parts and any(parts.groups()):
                a, b = parts.groups()
                start = int(a) if a else max(0, length - int(b))
                end = min(int(b), end) if a and b else end
            if not parts or not any(parts.groups()) or start > end:
                handler.send_response(416)
                handler.send_header("Content-Range", f"bytes */{length}")
                handler.send_header("Content-Length", "0")
                handler.end_headers()
                return
            code = 206
        handler.send_response(code)
        handler.send_header("Content-Type", MEDIA_TYPES[path.suffix.lower()])
        handler.send_header("Accept-Ranges", "bytes")
        handler.send_header("Content-Length", str(end - start + 1))
        handler.send_header("Cache-Control", "no-store")
        if code == 206:
            handler.send_header("Content-Range", f"bytes {start}-{end}/{length}")
        handler.end_headers()
        if handler.command == "HEAD":
            return
        media.seek(start)
        remaining = end - start + 1
        while remaining:
            chunk = media.read(min(remaining, 128 * 1024))
            if not chunk:
                break
            handler.wfile.write(chunk)
            remaining -= len(chunk)


def handle(handler, url):
    if url.path in ("/microduck/", "/microduck") or (
        url.path == "/result-preview.html" and urllib.parse.parse_qs(url.query).get("agent") == ["ubuntu-04"]
    ):
        handler.send(PAGE.read_bytes(), mime="text/html; charset=utf-8")
    elif url.path == "/api/microduck/current":
        row, _ = read_current()
        handler.send(dict(row, observed_at=time.time()))
    elif url.path.startswith("/microduck/"):
        row, path = read_current()
        if path and url.path == f"/microduck/{row['job']}/rollout":
            try:
                send_media(handler, path)
            except (BrokenPipeError, ConnectionResetError):
                pass
            except FileNotFoundError:
                handler.send({"error": "Rollout no longer available"}, 404)
        else:
            handler.send({"error": "No matching current rollout"}, 404)
    else:
        return False
    return True
