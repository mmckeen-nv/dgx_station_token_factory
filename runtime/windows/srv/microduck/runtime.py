"""Local controller for the single MicroDuck worker, using a systemd-owned socket."""
import hashlib
import json
import os
import re
import signal
import socket
import subprocess
import time
import uuid
from pathlib import Path

ROOT = Path("__DGX_SERVICE_ROOT__/microduck")
JOBS = ROOT / "jobs"
CURRENT = ROOT / "state/current.json"
TASK = "IsaacContrib-Velocity-Flat-MicroDuck"
BIN = ROOT / "IsaacLab/.venv/bin"
GPU = os.environ["MICRODUCK_GPU_UUID"]
ACTIVE = {"training", "evaluating"}
PAUSES = [Path("__DGX_SERVICE_ROOT__/state/PAUSE"), ROOT / "STOP"]
env = dict(os.environ, CUDA_VISIBLE_DEVICES=GPU, OMP_NUM_THREADS="4",
           OPENBLAS_NUM_THREADS="4", PYTHONUNBUFFERED="1", NO_COLOR="1")


def publish(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, allow_nan=False) + "\n")
    tmp.replace(path)


class Controller:
    def __init__(self):
        self.state = json.loads(CURRENT.read_text()) if CURRENT.exists() else {
            "task": TASK, "state": "ready", "gpu": "RTX PRO 4000"}
        self.process = None
        self.suspended = False
        self.last_tick = 0
        if self.state["state"] in ACTIVE:
            self.state.update(state="interrupted", error="Controller restarted")
        self.save()

    def save(self):
        self.state["updated_at"] = int(time.time())
        if self.state.get("job"):
            publish(self.directory / "status.json", self.state)
        publish(CURRENT, self.state)

    @property
    def directory(self):
        return JOBS / self.state["job"]

    def checkpoint(self):
        if not self.state.get("job"):
            return None
        files = self.directory.glob("logs/rsl_rl/*/*/model_*.pt")
        return max((p for p in files if re.fullmatch(r"model_\d+\.pt", p.name)
                    and p.stat().st_size > 0),
                   key=lambda p: int(p.stem.split("_")[-1]), default=None)

    def launch(self, command, stage):
        with (self.directory / (stage + ".log")).open("ab") as log:
            self.process = subprocess.Popen(command, cwd=self.directory, env=env, stdout=log,
                                            stderr=subprocess.STDOUT, start_new_session=True)
        self.state.update(state=stage, paused=False)
        self.state.pop("error", None)
        self.save()

    def start(self, req):
        if self.process:
            return
        if any(p.exists() for p in PAUSES):
            raise ValueError("Operator hold is active")
        n, iters, seed = (req[k] for k in ("envs", "iterations", "seed"))
        if any(type(v) is not int for v in (n, iters, seed)) or n not in (32, 64, 128) or not (5 <= iters <= 1000 and 0 <= seed <= 2147483647):
            raise ValueError("Use 32/64/128 environments, 5–1000 iterations and a nonnegative 32-bit seed")
        free = subprocess.check_output(["nvidia-smi", "-i", GPU, "--query-gpu=memory.free",
                                         "--format=csv,noheader,nounits"], timeout=8, text=True)
        if int(free.strip()) < 8192:
            raise ValueError("Training GPU has less than 8 GiB free")
        if os.statvfs(JOBS).f_bavail * os.statvfs(JOBS).f_frsize < 2 * 1024**3:
            raise ValueError("Training volume has less than 2 GiB free")
        parent = None if req.get("fresh") else self.checkpoint()
        job = time.strftime("walk-%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]
        (JOBS / job).mkdir()
        self.state = dict(job=job, task=TASK, started_at=int(time.time()), envs=n, iterations=iters,
                          seed=seed, iteration=0, steps=0, gpu="NVIDIA RTX PRO 4000", gpu_uuid=GPU,
                          parent=str(parent.relative_to(JOBS)) if parent else None, source="ubuntu-04 worker socket")
        cmd = [BIN / "isaaclab", "train", "--task", TASK, "--rl_library", "rsl_rl", "--num_envs", str(n),
               "--max_iterations", str(iters), "--seed", str(seed), "--device", "cuda:0",
               "--run_name", job, "--logger", "tensorboard"]
        if parent:
            cmd.extend(["--checkpoint", parent])
        cmd.append(f"agent.save_interval={min(50, iters)}")
        self.launch(cmd, "training")

    def evaluate(self):
        if self.process or self.state.get("rollout"):
            return
        if any(p.exists() for p in PAUSES):
            raise ValueError("Operator hold is active")
        checkpoint = self.checkpoint()
        if not checkpoint:
            raise ValueError("Training has not produced a checkpoint yet")
        self.state["checkpoint"] = checkpoint.name
        self.launch([BIN / "python", ROOT / "rollout.py", "--checkpoint", checkpoint,
                     "--output-dir", self.directory, "--steps", "300", "--seed", "123",
                     "--command-mps", "0.15"], "evaluating")

    def finish_evaluation(self):
        report = json.loads((self.directory / "evaluation.json").read_text())
        checkpoint = self.checkpoint()
        if checkpoint is None or report.get("checkpoint") != checkpoint.name:
            raise ValueError("Evaluation references a different checkpoint")
        with checkpoint.open("rb") as weights:
            digest = hashlib.file_digest(weights, "sha256").hexdigest()
        if digest != report.get("checkpoint_sha256"):
            raise ValueError("Evaluation checkpoint digest mismatch")
        if (report.get("steps", 0) < 1 or report.get("frames", 0) < 2
                or not (self.directory / "rollout.mp4").stat().st_size):
            raise ValueError("Policy evaluation did not produce a playable episode")
        self.state.update(state="completed", evaluation=report, rollout={
            "file": "rollout.mp4", "checkpoint": checkpoint.name})

    def progress(self):
        with (self.directory / "training.log").open("rb") as log:
            log.seek(max(0, os.fstat(log.fileno()).st_size - 65536))
            tail = re.sub(r"\x1b\[[0-9;]*[a-zA-Z]", "", log.read().decode(errors="replace"))
        for key, pattern, cast in [
            ("iteration", r"Learning iteration\s+(\d+)", int), ("steps", r"Total (?:time)?steps:\s*([\d,]+)", int),
            ("mean_reward", r"Mean reward:\s*(-?\d+(?:\.\d+)?)", float)]:
            matches = re.findall(pattern, tail, re.IGNORECASE)
            if matches:
                self.state[key] = cast(matches[-1].replace(",", ""))
        ckpt = self.checkpoint()
        if ckpt:
            self.state["checkpoint"] = ckpt.name

    def tick(self):
        if self.process is None or time.monotonic() - self.last_tick < 1:
            return
        self.last_tick = time.monotonic()
        code = self.process.poll()
        held = any(p.exists() for p in PAUSES)
        if code is None and held != self.suspended:
            os.killpg(self.process.pid, signal.SIGSTOP if held else signal.SIGCONT)
            self.state["paused"] = self.suspended = held
        stage = self.state["state"]
        if stage == "training":
            self.progress()
        if code is None:
            self.save()
            return
        self.process = None
        self.suspended = False
        if code:
            self.state.update(state="failed", error=f"{stage} exited {code}. Inspect {stage}.log")
        elif stage == "training":
            self.state["state"] = "trained"
            self.save()
            if not held:
                self.evaluate()
            return
        else:
            self.finish_evaluation()
        self.save()


def main():
    controller = Controller()
    server = socket.socket(fileno=3)
    server.settimeout(1)
    while True:
        try:
            controller.tick()
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            controller.state.update(error=str(exc))
            if controller.process is None:
                controller.state["state"] = "failed"
            controller.save()
        try:
            client, _ = server.accept()
        except TimeoutError:
            continue
        with client:
            client.settimeout(3)
            try:
                request = json.loads(client.makefile("rb").readline(1024))
                if request["action"] == "start":
                    controller.start(request)
                elif request["action"] == "evaluate":
                    controller.evaluate()
                elif request["action"] != "status":
                    raise ValueError("Use status, start or evaluate")
                result = controller.state
            except (ValueError, TypeError, KeyError, OSError, subprocess.SubprocessError) as exc:
                result = {"error": str(exc)}
            try:
                client.sendall(json.dumps(result).encode() + b"\n")
            except OSError:
                pass


if __name__ == "__main__":
    main()
