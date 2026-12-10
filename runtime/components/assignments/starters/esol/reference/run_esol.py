#!/usr/bin/env python
"""ESOL/Delaney solubility modeling experiment (job-900001, worker ubuntu-03).

Nonclinical computational property research on measured aqueous solubility.
No efficacy, clinical, synthesis or wet-lab claims.

Protocol:
  - Data: /workspace/data/esol.csv (1128 measured rows, sha256 in provenance.json)
  - Split: Bemis-Murcko scaffold-based grouped split, seed 0, 80/20.
    Scaffold groups assigned by majority scaffold; GroupShuffleSplit so all
    molecules sharing a scaffold stay on one side. This held-out split is
    created ONCE here and never tuned against: models use an inner scaffold
    validation split (10% of train) for reporting only.
  - Models: (1) mean baseline, (2) ridge on RDKit descriptors, (3) random
    forest on the same descriptors (bounded, n_estimators=300, 2 threads).
  - Metrics: MAE, RMSE, R2 in log10(mol/L) units on the untouched test split.
"""
import hashlib, json, os, time
import numpy as np
import pandas as pd
from rdkit import Chem, RDLogger
from rdkit.Chem import Descriptors, rdMolDescriptors, rdFingerprintGenerator
from rdkit.Chem.Scaffolds import MurckoScaffold
from sklearn.model_selection import GroupShuffleSplit
from sklearn.dummy import DummyRegressor
from sklearn.linear_model import Ridge
from sklearn.ensemble import RandomForestRegressor
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score

RDLogger.DisableLog("rdApp.*")
SEED = 0
N_THREADS = 2
OUT = os.getcwd()
DATA = os.environ.get("ESOL_CSV", "/workspace/data/esol.csv")

DESC_NAMES = [
    "MolLogP", "MolWt", "TPSA", "NumHDonors", "NumHAcceptors", "NumRotatableBonds",
    "RingCount", "HeavyAtomCount", "FractionCSP3", "NumAromaticRings", "NumAliphaticRings",
    "LabuteASA", "BalabanJ", "BertzCT", "MolMR", "NumAtomStereoCenters", "MinAbsPartialCharge",
    "MaxPartialCharge", "NumHeteroatoms", "NHOHCount", "NOCount", "SaturatedRings",
]

def descriptors(mol):
    f = Descriptors
    return [
        f.MolLogP(mol), f.MolWt(mol), f.TPSA(mol), f.NumHDonors(mol), f.NumHAcceptors(mol),
        f.NumRotatableBonds(mol), f.RingCount(mol), mol.GetNumHeavyAtoms(), f.FractionCSP3(mol),
        rdMolDescriptors.CalcNumAromaticRings(mol), rdMolDescriptors.CalcNumAliphaticRings(mol),
        f.LabuteASA(mol), f.BalabanJ(mol), f.BertzCT(mol), f.MolMR(mol), rdMolDescriptors.CalcNumAtomStereoCenters(mol),
        f.MinAbsPartialCharge(mol), f.MaxPartialCharge(mol), f.NumHeteroatoms(mol),
        f.NHOHCount(mol), f.NOCount(mol), rdMolDescriptors.CalcNumSaturatedRings(mol),
    ]

def main():
    t0 = time.time()
    df = pd.read_csv(DATA)
    sha = hashlib.sha256(open(DATA, "rb").read()).hexdigest()
    if sha != "8c06a76f0c6487d29ab0f903e6a7a7139f189ab3c1178f159c8be8964602f189":
        raise ValueError("Unexpected ESOL dataset digest")
    y_col = "measured log solubility in mols per litre"
    rows, failed = [], []
    for i, r in df.iterrows():
        m = Chem.MolFromSmiles(r["smiles"])
        if m is None:
            failed.append(r["Compound ID"]); continue
        scaf = MurckoScaffold.MurckoScaffoldSmiles(mol=m)
        rows.append(dict(idx=i, cid=r["Compound ID"], smiles=r["smiles"], y=float(r[y_col]), scaffold=scaf, **dict(zip(DESC_NAMES, descriptors(m)))))
    d = pd.DataFrame(rows)
    d["y"] = d.pop("y")
    # circular fingerprints for the RF featurizer candidate
    gen = rdFingerprintGenerator.GetMorganGenerator(radius=2, fpSize=512)
    X_fp = np.array([gen.GetFingerprintAsNumPy(Chem.MolFromSmiles(s)) for s in d["smiles"]], dtype=np.uint8)

    # --- untouched held-out split (scaffold-based) ---
    gss = GroupShuffleSplit(n_splits=1, test_size=0.2, random_state=SEED)
    tr, te = next(gss.split(d, groups=d["scaffold"]))
    d.loc[:, "split"] = "train"
    d.iloc[te, d.columns.get_loc("split")] = "test"
    test_ids = set(d.index[te])

    Xtr = d.loc[tr, DESC_NAMES].to_numpy(); Xte = d.loc[te, DESC_NAMES].to_numpy()
    ytr = d["y"].to_numpy()[tr]; yte = d["y"].to_numpy()[te]

    models = {
        "mean_baseline": DummyRegressor(strategy="mean"),
        "ridge_descriptors": Ridge(alpha=1.0),
        "random_forest_descriptors": RandomForestRegressor(n_estimators=300, random_state=SEED, n_jobs=N_THREADS, min_samples_leaf=2),
    }
    metrics, preds = {}, {}
    for name, mdl in models.items():
        mdl.fit(Xtr, ytr)
        p = mdl.predict(Xte)
        preds[name] = p
        metrics[name] = dict(
            mae=round(mean_absolute_error(yte, p), 4),
            rmse=round(float(np.sqrt(mean_squared_error(yte, p))), 4),
            r2=round(r2_score(yte, p), 4),
        )

    # inner scaffold validation split (never the held-out test) for honest model choice notes
    gss2 = GroupShuffleSplit(n_splits=1, test_size=0.1, random_state=SEED)
    vt, vv = next(gss2.split(tr, groups=d["scaffold"].to_numpy()[tr]))
    tr_idx = tr[vt]; val_idx = tr[vv]
    val_metrics = {}
    for name, mdl in models.items():
        mdl.fit(d.loc[tr_idx, DESC_NAMES].to_numpy(), d["y"].to_numpy()[tr_idx])
        pv = mdl.predict(d.loc[val_idx, DESC_NAMES].to_numpy())
        val_metrics[name] = dict(mae=round(mean_absolute_error(d["y"].to_numpy()[val_idx], pv), 4))
    # refit on full train for test predictions
    for name, mdl in models.items():
        mdl.fit(Xtr, ytr); preds[name] = mdl.predict(Xte)

    d["scaffold"] = d["scaffold"].fillna("")
    out = d[["idx", "cid", "smiles", "scaffold", "split", "y"] + DESC_NAMES].copy()
    for name, p in preds.items():
        out["pred_" + name] = np.nan
        out.loc[te, "pred_" + name] = p
    out["abs_err_best_model"] = np.abs(out["pred_random_forest_descriptors"] - out["y"])
    out.to_csv(os.path.join(OUT, "predictions.csv"), index=False)

    top_err = out[out.split == "test"].nlargest(12, "abs_err_best_model")[["cid", "smiles", "y", "pred_random_forest_descriptors", "abs_err_best_model", "MolLogP", "MolWt"]]
    top_err.to_csv(os.path.join(OUT, "top_errors.csv"), index=False)

    meta = dict(
        seed=SEED, data_sha256=sha, n_rows=len(d),
        n_failed_parse=len(failed), n_scaffolds=int(d["scaffold"].nunique()),
        n_train=int(len(tr)), n_test=int(len(te)),
        test_scaffolds=int(d.iloc[te]["scaffold"].nunique()),
        y_units="log10 mol/L (measured aqueous solubility, ESOL/Delaney)",
        split="GroupShuffleSplit on Bemis-Murcko scaffold groups, seed 0, test_size 0.2",
        test_metrics=metrics, inner_val_mae=val_metrics,
        inner_val_note="Inner 10% scaffold split used for model-comparison reporting only; held-out test labels never used for tuning.",
        rf_params=dict(n_estimators=300, min_samples_leaf=2, random_state=SEED),
        ridge_alpha=1.0, descriptor_names=DESC_NAMES,
        runtime_s=round(time.time() - t0, 1),
        limitations=[
            "Single split/seed; scaffold-based split is harder than random splits and no seed variation was run this turn.",
            "RF hyperparameters fixed a priori (bounded); no test-based tuning was performed.",
            "Descriptors are 2D RDKit descriptors only; no 3D or quantum descriptors.",
            "Results are regression on measured log solubility; not a validation of any biological or synthesis claim.",
        ],
    )
    json.dump(meta, open(os.path.join(OUT, "metrics.json"), "w"), indent=2)
    print(json.dumps({k: meta[k] for k in ("n_train", "n_test", "n_scaffolds", "test_metrics", "inner_val_mae", "runtime_s")}, indent=2))

if __name__ == "__main__":
    main()
