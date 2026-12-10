"""Read the trainer's saved measurements for the native Viser control panel."""
import json
import re


def training_status_text(root, checkpoint):
    if (root / 'state/current.json').is_file():
        state = json.loads((root / 'state/current.json').read_text())
        job = checkpoint.relative_to(root / 'jobs').parts[0]
        lines = ['### MicroDuck walking', f'Playing **{checkpoint.stem}** from `{job}`.']
        lines.append(f"**Trainer** · {state['state']} · {state.get('envs', 0)} parallel robots")
        lines.append(f"Iteration {state.get('iteration', 0)} · {state.get('steps', 0):,} environment steps")
        if state.get('mean_reward') is not None:
            lines.append(f"Mean reward {state['mean_reward']:.2f}")
        return '\n\n'.join(lines)
    playback = checkpoint.parent.name.rsplit('_', 1)[-1]
    lines = ['### MicroDuck walking', f'Playing **{checkpoint.stem}** from `{playback}`.']
    jobs = sorted((root / 'jobs').glob('*/status.json'), reverse=True)
    if not jobs:
        return '\n\n'.join(lines)
    try:
        path = jobs[0]
        state = json.loads(path.read_text())
        count = state['params']['iterations']
        environments = state['params']['envs']
        with path.with_name('train.log').open('rb') as log:
            log.seek(max(0, log.seek(0, 2) - 24000))
            tail = log.read().decode('utf-8', errors='replace')
        matches = re.findall(r'Learning iteration\s+(\d+)', tail)
        step = matches[-1] if matches else 'starting'
        reward = re.findall(r'Mean reward:\s*([-+\d.eE]+)', tail)
        falls = re.findall(r'Episode_Termination/fell_over:\s*([-+\d.eE]+)', tail)
        lines += [f"**Latest training** · {state['state']} · {environments} parallel robots",
                  f"Run `{state['id']}` · iteration {step} of {count}"]
        if reward and falls:
            lines.append(f"Mean reward {float(reward[-1]):.2f} · "
                         f"{float(falls[-1]):.0%} of completed episodes ended in a fall.")
    except (OSError, ValueError, KeyError):
        lines.append('Waiting for the next trainer report.')
    return '\n\n'.join(lines)
