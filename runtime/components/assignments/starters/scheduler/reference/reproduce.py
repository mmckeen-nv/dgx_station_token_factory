import json, os
from experiments import run_experiments

def main():
    jobs = json.load(open("/workspace/inputs/jobs.json"))
    exp = json.load(open("/workspace/inputs/experiment.json"))
    out = "/workspace/deliverables/R03/outputs"
    run_experiments(jobs, exp["seeds"], out)
    print("done")

if __name__ == "__main__":
    main()
