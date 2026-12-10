import json, hashlib, os, platform, sys, random
from simulator import simulate
from analysis import summarize

def _hash_obj(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True).encode()).hexdigest()

def _jitter(jobs, seed):
    rng = random.Random(seed)
    out = []
    for j in jobs:
        nj = dict(j)
        nj["duration"] = j["duration"] * (0.8 + 0.4 * rng.random())
        out.append(nj)
    return out

def _imbalance(jobs):
    # one project supplies 70% of work: scale durations of first project?
    # Make a copy where project 'knowledge' durations boosted? Simpler: assign 70% total duration to one project by scaling.
    out = [dict(j) for j in jobs]
    # compute totals per project
    totals = {}
    for j in out:
        totals[j["project"]] = totals.get(j["project"], 0) + j["duration"]
    # choose project with max total as dominant; scale its durations so total ~70%
    dominant = max(totals, key=lambda p: totals[p])
    other_total = sum(v for k,v in totals.items() if k != dominant)
    target_dominant = other_total * (70/30)
    scale = target_dominant / totals[dominant] if totals[dominant] else 1
    for j in out:
        if j["project"] == dominant:
            j["duration"] = j["duration"] * scale
    return out

def run_experiments(jobs, seeds, output_dir):
    os.makedirs(output_dir, exist_ok=True)
    raw_dir = os.path.join(output_dir, "raw")
    os.makedirs(raw_dir, exist_ok=True)
    policies = ["fifo", "sjf", "round_robin"]
    quantum = 5
    # input hash
    input_hash = _hash_obj(jobs)
    results = {"seeds": [], "policies": policies, "quantum": quantum, "input_hash": input_hash}
    aggregates = {p: [] for p in policies}
    for seed in seeds:
        jittered = _jitter(jobs, seed)
        imb = _imbalance(jittered)
        case_jobs = {"base": jittered, "imbalance": imb}
        seed_entry = {"seed": seed, "cases": {}}
        for case_name, cj in case_jobs.items():
            case_entry = {}
            for p in policies:
                recs = simulate(cj, p, quantum)
                # save raw
                raw_path = os.path.join(raw_dir, f"seed{seed}_{case_name}_{p}.json")
                with open(raw_path, "w") as f:
                    json.dump(recs, f)
                m = summarize(recs)
                case_entry[p] = {"metrics": m, "raw_path": raw_path}
                aggregates[p].append((seed, case_name, m))
            seed_entry["cases"][case_name] = case_entry
        results["seeds"].append(seed_entry)
    # aggregate summary
    agg_summary = {}
    for p in policies:
        ms = [x[2]["mean_wait"] for x in aggregates[p]]
        agg_summary[p] = {
            "mean_wait_across_runs": sum(ms)/len(ms),
            "n_runs": len(ms),
        }
    results["aggregates"] = agg_summary
    results["environment"] = {
        "python": sys.version,
        "platform": platform.platform(),
    }
    out_path = os.path.join(output_dir, "experiments.json")
    with open(out_path, "w") as f:
        json.dump(results, f, indent=2)
    return results
