"""Native Isaac Lab playback with a private Viser endpoint and bounded resources."""
import os,sys,json,time,threading,subprocess,signal
from pathlib import Path
os.environ.setdefault('CUDA_VISIBLE_DEVICES','0');os.environ.setdefault('OMP_NUM_THREADS','2');os.environ.setdefault('OPENBLAS_NUM_THREADS','2');os.environ.setdefault('WANDB_MODE','disabled')
root=Path(os.environ.get('MICRODUCK_ROOT','__DGX_LINUX_HOME__/work/isaac-microduck-20261028'))
windows_station = bool(os.environ.get('MICRODUCK_GPU_UUID'))
if windows_station:
 os.environ['CUDA_VISIBLE_DEVICES'] = os.environ['MICRODUCK_GPU_UUID']
import torch
torch.set_num_threads(2);props=torch.cuda.get_device_properties(0);torch.cuda.set_per_process_memory_fraction(4*1024**3/props.total_memory,0)
from isaaclab_visualizers.viser.viser_visualizer import ViserVisualizer
original=ViserVisualizer.__init__
def private_viewer(self,cfg):
 cfg.enable_live_plots=False;cfg.enable_markers=False;cfg.backend.show_particles=False
 cfg.backend.bind_address='__DGX_LOOPBACK__';cfg.backend.port=41088;cfg.backend.open_browser=False;cfg.backend.share=False
 original(self,cfg)
ViserVisualizer.__init__=private_viewer
original_step=ViserVisualizer.step
stats={'at':time.monotonic(),'frames':0,'sim_dt':0.0}
_focused_clients = {}
_trunk_index = None
_camera_check = 0.0


def frame_robot_for_new_clients(visualizer):
 global _trunk_index, _camera_check
 if visualizer._viewer is None:
  return
 now = time.monotonic()
 if now - _camera_check < 0.12:
  return
 _camera_check = now
 clients = visualizer._viewer._server.get_clients()
 for stale in _focused_clients.keys() - clients.keys():
  del _focused_clients[stale]
 if not clients:
  return
 if _trunk_index is None:
  labels = visualizer.backend.model.body_label
  _trunk_index = next((i for i, label in enumerate(labels) if 'trunk_base' in str(label)), -1)
 if _trunk_index < 0:
  return
 x, y, z = map(float, visualizer.backend.state_0.body_q.numpy()[_trunk_index, :3])
 target = (x, y, z + 0.025)
 for ident, client in clients.items():
  since, previous = _focused_clients.setdefault(ident, (now, None))
  if now - since < 1:
   continue
  if previous is None:
   with client.atomic():
    client.camera.up_direction = (0.0, 0.0, 1.0)
    client.camera.position = (x + 0.50, y - 0.70, z + 0.34)
    client.camera.look_at = target
    client.camera.fov = 0.74
  else:
   delta = tuple(a - b for a, b in zip(target, previous))
   if sum(v * v for v in delta) < 0.12 ** 2:
    continue
   # The environment respawns the robot at a random XY offset each episode.
   # Translate the user's existing camera/orbit by the actual body displacement.
   eye = tuple(a + b for a, b in zip(client.camera.position, delta))
   look = tuple(a + b for a, b in zip(client.camera.look_at, delta))
   with client.atomic():
    client.camera.position = eye
    client.camera.look_at = look
  _focused_clients[ident] = (since, target)

def measured_step(self,dt):
 original_step(self,dt)
 frame_robot_for_new_clients(self)
 if self._viewer is not None and self._viewer._server.get_clients() and not self._paused_rendering:
  stats['frames']+=1;stats['sim_dt']+=dt
 now=time.monotonic();elapsed=now-stats['at']
 if elapsed>=3:
  maybe_update_policy()
  if self._viewer is not None:
   from training_panel import training_status_text
   text=training_status_text(root, checkpoint)
   if not hasattr(self,'_training_panel'):
    self._training_panel=self._viewer._server.gui.add_markdown(text,order=-1000)
   elif self._training_panel.content!=text:
    self._training_panel.content=text
  target=(root/'visualizer/source-rate.json');tmp=target.with_suffix('.tmp')
  tmp.write_text(json.dumps({'at':time.time(),'seconds':elapsed,'pose_updates':stats['frames'],'source_pose_fps':stats['frames']/elapsed,'simulated_seconds':stats['sim_dt'],'sim_seconds_per_wall_second':stats['sim_dt']/elapsed,'plots_enabled':False,'markers_enabled':False,'num_envs':1}));tmp.replace(target)
  stats.update(at=now,frames=0,sim_dt=0.0)
ViserVisualizer.step=measured_step
root.joinpath('visualizer').mkdir(exist_ok=True)
def latest_checkpoint():
 if windows_station:
  candidates=list((root/'jobs').glob('*/logs/rsl_rl/microduck_velocity_flat/*/model_*.pt'))
 else:
  candidates=list((root/'IsaacLab/logs/rsl_rl/microduck_velocity_flat').glob('*/model_*.pt'))
 stable=[p for p in candidates if p.stat().st_size>0 and time.time()-p.stat().st_mtime>10]
 return max(stable,key=lambda p:p.stat().st_mtime) if stable else None
checkpoint=latest_checkpoint()
if checkpoint is None:raise RuntimeError('Waiting for the first fresh training checkpoint')
root.joinpath('visualizer/current-checkpoint.json').write_text(json.dumps({'checkpoint':str(checkpoint),'selected_at':time.time()}))
# Apply policies between environment steps. The live browser session persists.
from rsl_rl.runners import OnPolicyRunner
_native_load = OnPolicyRunner.load
_playback_runner = None
_last_policy_check = 0.0
def remember_runner(self, *args, **kwargs):
 global _playback_runner
 result = _native_load(self, *args, **kwargs)
 _playback_runner = self
 return result
OnPolicyRunner.load = remember_runner

def maybe_update_policy():
 global checkpoint, _last_policy_check
 now = time.monotonic()
 if _playback_runner is None or now - _last_policy_check < 15:
  return
 _last_policy_check = now
 new = latest_checkpoint()
 if new is None or new == checkpoint:
  return
 # OnPolicyRunner.get_inference_policy returns alg.get_policy() itself. The
 # runner's normal strict load updates that same actor on the simulation thread.
 _native_load(_playback_runner, str(new))
 checkpoint = new
 state = root / 'visualizer/current-checkpoint.json'
 temp = state.with_suffix('.tmp')
 temp.write_text(json.dumps({'checkpoint':str(new),'selected_at':time.time()}))
 temp.replace(state)
 print(f'Applied newer MicroDuck policy: {new}', flush=True)
def guard():
 while True:
  time.sleep(5)
  selection=['-i',os.environ['MICRODUCK_GPU_UUID']] if windows_station else []
  free=int(subprocess.check_output(['nvidia-smi',*selection,'--query-gpu=memory.free','--format=csv,noheader,nounits'],text=True).strip())
  if free < (4096 if windows_station else 16384) or (root/'visualizer/STOP').exists() or (windows_station and ((root/'STOP').exists() or Path('__DGX_SERVICE_ROOT__/state/PAUSE').exists())):os.kill(os.getpid(),signal.SIGINT);return
threading.Thread(target=guard,daemon=True).start()
print(json.dumps({'native_backend':'Isaac Lab / Newton / Viser','checkpoint':str(checkpoint),'source':'210ee799cf32185fae48f3207a71310a2532bd2a','private_port':41088}),flush=True)
from isaaclab.cli import play
play(['--rl_library','rsl_rl','--task','IsaacContrib-Velocity-Flat-MicroDuck','--num_envs','1','--checkpoint',str(checkpoint),'--device','cuda:0','--visualizer','viser','--real-time','--seed','123'])

