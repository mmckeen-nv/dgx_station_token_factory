"""Owned Isaac Lab entrypoint. The outer job monitor enforces the whole-process VRAM budget."""
import os,sys,json
from pathlib import Path
os.environ.setdefault('CUDA_VISIBLE_DEVICES','0');os.environ.setdefault('OMP_NUM_THREADS','4');os.environ.setdefault('OPENBLAS_NUM_THREADS','4');os.environ.setdefault('WANDB_MODE','disabled')
import torch
torch.set_num_threads(4)
if not torch.cuda.is_available():raise RuntimeError('CUDA training is required; no CPU substitute')
props=torch.cuda.get_device_properties(0);torch.cuda.set_per_process_memory_fraction((12*1024**3)/props.total_memory,0)
print(json.dumps({'cuda':torch.version.cuda,'gpu':props.name,'torch':torch.__version__,'training':True}),flush=True)
from isaaclab.cli import train
train(sys.argv[1:])
