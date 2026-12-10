Train the MicroDuck biped to walk using Isaac Lab on this Windows DGX Station. Own the experiment: check the current run, choose a seed, number of parallel environments and training length, launch one job, follow its progress, evaluate a saved policy and use that evidence to choose the next experiment. Use the Station's local training client.

    python3 /run/worker-control/microduck.py status
    python3 /run/worker-control/microduck.py start --envs N --iterations N --seed N
    python3 /run/worker-control/microduck.py evaluate

Allowed environments: 32, 64 or 128. Allowed iterations: 5–1000. Read the actual command response and keep the returned job ID. If a start request returns an existing job, use its returned seed, environment count and iterations as the actual settings. Reuse the active job across turns. During a run, record meaningful changes in iterations, steps, reward and saved checkpoints. On completion, evaluate its checkpoint and record measured walking outcomes, including falls or inadequate progress. Respect the Station hold. If the client or trainer is unavailable, report its exact error and retry at the next turn. The current trainer is the source of truth for this job. The live constellation displays its metrics and recorded policy evaluation automatically.

Save your experiment request, returned run and evaluation receipts and conclusions in /workspace/deliverables/job-900001. Validate and publish your report with the worker’s existing helper, `python3 /home/worker/tools/publish_output.py --help`. A locomotion improvement requires a measured comparable evaluation. After a complete evaluation, start another experiment informed by its outcome.
