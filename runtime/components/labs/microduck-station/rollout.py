"""Evaluate one local Isaac Lab MicroDuck PPO checkpoint and film its first episode."""

import argparse
import hashlib
import json
import os
import subprocess
import tempfile
import sys
from datetime import datetime, timezone
from pathlib import Path

TASK = "IsaacContrib-Velocity-Flat-MicroDuck"
WIDTH, HEIGHT = 640, 360


def select_gpu():
    inventory = subprocess.check_output(
        ["nvidia-smi", "--query-gpu=uuid,name", "--format=csv,noheader"], text=True
    )
    matches = [row.split(",", 1)[0].strip() for row in inventory.splitlines() if "RTX PRO 4000" in row]
    if len(matches) != 1:
        raise RuntimeError("Expected exactly one RTX PRO 4000")
    os.environ["CUDA_VISIBLE_DEVICES"] = matches[0]
    os.environ["CUDA_DEVICE_ORDER"] = "PCI_BUS_ID"
    os.environ["CUBLAS_WORKSPACE_CONFIG"] = ":4096:8"
    os.environ["OMP_NUM_THREADS"] = "2"
    return matches[0]


class Film:
    """Raytrace visual geometry using the current authoritative Newton state."""

    def __init__(self, simulation, folder, fps, root_height):
        import numpy as np
        import warp as wp
        from newton import GeoType, ShapeFlags
        from newton.sensors import SensorCamera
        from scipy.spatial.transform import Rotation

        self.scene = simulation.backend_manager.get_scene_data_backend()
        model = self.scene.model
        # The task floor is authored as a collision plane. Make that same plane visible.
        plane_ids = np.flatnonzero(model.shape_type.numpy() == int(GeoType.PLANE))
        if len(plane_ids):
            flags = model.shape_flags.numpy()
            flags[plane_ids] |= int(ShapeFlags.VISIBLE)
            model.shape_flags.assign(flags)
        model.bvh_build_shapes(self.scene.state)
        self.camera = SensorCamera(model)
        self.camera.create_default_light()
        self.camera.set_ambient_light((0.5, 0.52, 0.55), (0.2, 0.21, 0.23))
        self.camera.default_render_config.enable_shadows = True
        self.camera.default_clear_data.clear_color = 0xFF493222
        if len(plane_ids):
            self.camera.default_render_config.enable_textures = True
            self.camera.assign_checkerboard_material(shape_indices=plane_ids, checker_size=5)
        self.rays = self.camera.compute_camera_rays_pinhole(WIDTH, HEIGHT, camera_fov=0.65, device=model.device)
        self.image = self.camera.allocate_image_color(1, WIDTH, HEIGHT)
        self.root_height = root_height
        self.offset = np.array([0.32, -0.47, 0.19])
        backwards = self.offset / np.linalg.norm(self.offset)
        right = np.cross([0., 0., 1.], backwards)
        right /= np.linalg.norm(right)
        self.rotation = Rotation.from_matrix(np.column_stack([right, np.cross(backwards, right), backwards])).as_quat()
        self.transforms = wp.empty(1, dtype=wp.transformf, device=model.device)
        self.folder = folder
        self.frames = 0
        self.encoder = subprocess.Popen(
            ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo",
             "-pixel_format", "rgb24", "-video_size", f"{WIDTH}x{HEIGHT}", "-framerate", str(fps),
             "-i", "pipe:0", "-an", "-vcodec", "libx264", "-threads", "2", "-preset", "fast",
             "-crf", "19", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(folder / "rollout.mp4")],
            stdin=subprocess.PIPE,
        )

    def capture(self, root):
        import numpy as np
        from PIL import Image

        target = np.array([root[0], root[1], self.root_height])
        pose = np.concatenate([target + self.offset, self.rotation]).astype(np.float32)
        self.transforms.assign(pose.reshape(1, 7))
        state = self.scene.state
        self.scene.model.bvh_refit_shapes(state)
        self.camera.update(state, self.transforms, self.rays, color_image=self.image)
        rgba = self.image.numpy()[0].view(np.uint8).reshape(HEIGHT, WIDTH, 4)
        rgb = np.ascontiguousarray(rgba[:, :, :3])
        self.encoder.stdin.write(rgb.tobytes())
        # Publish an actual frame even for a policy that falls immediately.
        if self.frames == 0 or self.frames == 5:
            Image.fromarray(rgb).save(self.folder / "poster.jpg", quality=90)
        self.frames += 1

    def close(self):
        try:
            self.encoder.stdin.close()
        finally:
            if self.encoder.wait(timeout=30):
                raise RuntimeError("ffmpeg failed to encode the policy rollout")


def evaluate(args, gpu_uuid, folder):
    import warp as wp
    wp.config.enable_backward = False
    import gymnasium as gym
    import numpy as np
    import torch
    from rsl_rl.runners import OnPolicyRunner
    import isaaclab.sim as sim_utils
    from isaaclab.utils import to_dict
    from isaaclab.utils.seed import configure_seed
    from isaaclab_rl.rsl_rl import RslRlVecEnvWrapper
    from isaaclab_tasks.utils import resolve_task_config

    if torch.cuda.device_count() != 1 or "RTX PRO 4000" not in torch.cuda.get_device_name(0):
        raise RuntimeError("The dedicated robotics GPU was not isolated")
    task_cfg, actor_cfg = resolve_task_config(TASK, "rsl_rl_cfg_entry_point", play_mode=True)
    task_cfg.seed = actor_cfg.seed = args.seed
    task_cfg.scene.num_envs = 1
    task_cfg.sim.device = actor_cfg.device = "cuda:0"
    task_cfg.sim.visualizer_cfgs = []
    task_cfg.sim.physics.deterministic_mode = "run_to_run"
    task_cfg.events.reset_base.params["pose_range"] = {}
    cmd = task_cfg.commands.base_velocity
    cmd.rel_forward_envs = cmd.rel_turn_in_place_envs = cmd.rel_standing_envs = 0.
    cmd.ranges.lin_vel_x = (args.command_mps, args.command_mps)
    cmd.ranges.lin_vel_y = cmd.ranges.ang_vel_z = (0., 0.)
    for term in (task_cfg.commands.head_pose, task_cfg.commands.body_pose):
        term.ranges = tuple((0., 0.) for _ in term.ranges)
    sim_utils.create_new_stage()
    env = gym.make(TASK, cfg=task_cfg)
    try:
        sim_env = env.unwrapped
        wrapped = RslRlVecEnvWrapper(env, clip_actions=actor_cfg.clip_actions)
        runner = OnPolicyRunner(wrapped, to_dict(actor_cfg), log_dir=None, device="cuda:0")
        configure_seed(args.seed, torch_deterministic=True)
        runner.load(str(args.checkpoint))
        policy = runner.get_inference_policy(device="cuda:0")
        obs = wrapped.get_observations()
        robot = sim_env.scene["robot"]

        def root_position():
            return robot.data.root_link_pos_w.torch[0].detach().cpu().numpy().copy()

        start = root_position()
        pos = start.copy()
        dt = sim_env.step_dt
        # Record every second 50 Hz control step at the corresponding video frame rate.
        stride = max(1, round(1. / (dt * 25)))
        fps = 1. / (dt * stride)
        film = Film(sim_env.sim, folder, fps, float(start[2]))
        ended = False
        terminations = []
        try:
            film.capture(start)
            # Same-Step autoreset overwrites the terminal pose; tap the native recorder before it.
            original_pre_reset = sim_env.recorder_manager.record_pre_reset

            def observe_terminal(env_ids):
                nonlocal pos
                pos = root_position()
                if np.isfinite(pos).all():
                    film.capture(pos)
                terminations.extend(name for name in sim_env.termination_manager.active_terms
                                    if sim_env.termination_manager.get_term(name)[0].item())
                return original_pre_reset(env_ids)

            sim_env.recorder_manager.record_pre_reset = observe_terminal
            with torch.inference_mode():
                for step in range(1, args.steps + 1):
                    actual = sim_env.command_manager.get_command("base_velocity")[0].detach().cpu().numpy()
                    if not np.allclose(actual, [args.command_mps, 0., 0.], atol=1e-5):
                        raise RuntimeError(f"Unexpected command during evaluation: {actual}")
                    obs, _, dones, _ = wrapped.step(policy(obs))
                    ended = bool(dones[0].item())
                    if ended:
                        break
                    pos = root_position()
                    if step % stride == 0 or step == args.steps:
                        film.capture(pos)
        finally:
            film.close()
        duration = step * dt
        delta = pos - start
        finite = bool(np.isfinite(delta).all())
        return {
            "schema_version": 1, "task": TASK, "physics": "Isaac Lab / Newton MJWarp",
            "renderer": "Newton SensorCamera", "gpu": torch.cuda.get_device_name(0), "gpu_uuid": gpu_uuid,
            "seed": args.seed, "physics_determinism": "run_to_run", "steps_requested": args.steps, "steps": step, "control_dt_s": dt,
            "simulated_seconds": duration, "commanded_speed_mps": args.command_mps,
            "forward_distance_m": float(delta[0]) if finite else None,
            "lateral_distance_m": float(delta[1]) if finite else None,
            "mean_forward_speed_mps": float(delta[0] / duration) if finite else None,
            "episode_ended": ended, "termination": terminations,
            "frames": film.frames, "fps": fps, "width": WIDTH, "height": HEIGHT,
            "video": "rollout.mp4", "poster": "poster.jpg",
        }
    finally:
        env.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkpoint", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--steps", type=int, default=300)
    parser.add_argument("--seed", type=int, default=123)
    parser.add_argument("--command-mps", type=float, default=0.15)
    args = parser.parse_args()
    # Isaac Lab resolves its upstream preset through Hydra, which reads sys.argv.
    sys.argv = sys.argv[:1]
    if not 1 <= args.steps <= 1000 or not 0 < args.command_mps <= 0.4:
        parser.error("steps must be 1–1000 and commanded forward speed must be in (0, 0.4] m/s")
    args.checkpoint = args.checkpoint.resolve(strict=True)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    gpu_uuid = select_gpu()
    with args.checkpoint.open("rb") as source:
        digest = hashlib.file_digest(source, "sha256").hexdigest()
    with tempfile.TemporaryDirectory(dir=args.output_dir) as tmp:
        folder = Path(tmp)
        metrics = evaluate(args, gpu_uuid, folder)
        metrics.update(checkpoint=args.checkpoint.name, checkpoint_sha256=digest,
                       evaluated_at=datetime.now(timezone.utc).isoformat())
        (folder / "evaluation.json").write_text(json.dumps(metrics, indent=2, allow_nan=False) + "\n")
        for name in ("rollout.mp4", "poster.jpg", "evaluation.json"):
            os.replace(folder / name, args.output_dir / name)
        print(json.dumps(metrics), flush=True)


if __name__ == "__main__":
    main()
