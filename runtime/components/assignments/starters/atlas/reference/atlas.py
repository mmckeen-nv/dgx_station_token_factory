import argparse
import hashlib
import json
import os
import re
import time
from datetime import date


REQUIRED = ("doc_id", "tenant", "asset_id", "version", "valid_from", "body", "sha256")


def _is_int_not_bool(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _valid_iso(s):
    if not isinstance(s, str):
        return False
    try:
        date.fromisoformat(s)
        return True
    except ValueError:
        return False


def load_corpus(path):
    docs = []
    seen = set()
    with open(path, "r", encoding="utf-8") as f:
        for line_no, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError as e:
                raise ValueError(f"invalid JSON on line {line_no}: {e}")
            if not isinstance(obj, dict):
                raise ValueError(f"line {line_no}: document must be object")
            for key in REQUIRED:
                if key not in obj:
                    raise ValueError(f"line {line_no}: missing {key}")
            doc_id = obj["doc_id"]
            tenant = obj["tenant"]
            asset_id = obj["asset_id"]
            version = obj["version"]
            valid_from = obj["valid_from"]
            body = obj["body"]
            sha = obj["sha256"]
            if not isinstance(doc_id, str) or not doc_id:
                raise ValueError(f"line {line_no}: invalid doc_id")
            if doc_id in seen:
                raise ValueError(f"line {line_no}: duplicate doc_id {doc_id}")
            seen.add(doc_id)
            if not isinstance(tenant, str) or not tenant:
                raise ValueError(f"line {line_no}: invalid tenant")
            if not isinstance(asset_id, str) or not asset_id:
                raise ValueError(f"line {line_no}: invalid asset_id")
            if not _is_int_not_bool(version):
                raise ValueError(f"line {line_no}: version must be int")
            if not _valid_iso(valid_from):
                raise ValueError(f"line {line_no}: invalid valid_from")
            if not isinstance(body, str):
                raise ValueError(f"line {line_no}: invalid body")
            if not isinstance(sha, str) or len(sha) != 64:
                raise ValueError(f"line {line_no}: invalid sha256")
            calc = hashlib.sha256(body.encode("utf-8")).hexdigest()
            if calc != sha:
                raise ValueError(f"line {line_no}: sha256 mismatch")
            # reject extra? no
            docs.append({
                "doc_id": doc_id,
                "tenant": tenant,
                "asset_id": asset_id,
                "version": version,
                "valid_from": valid_from,
                "body": body,
                "sha256": sha,
            })
    return docs


def _eligible(documents, tenant, as_of):
    out = []
    for d in documents:
        if d["tenant"] != tenant:
            continue
        if as_of is not None and d["valid_from"] > as_of:
            continue
        out.append(d)
    return out


def _latest_per_asset(docs):
    best = {}
    for d in docs:
        a = d["asset_id"]
        if a not in best or d["version"] > best[a]["version"] or (d["version"] == best[a]["version"] and d["valid_from"] > best[a]["valid_from"]):
            # tie-break by valid_from then doc_id
            if a not in best:
                best[a] = d
            else:
                cur = best[a]
                if (d["version"], d["valid_from"], d["doc_id"]) > (cur["version"], cur["valid_from"], cur["doc_id"]):
                    best[a] = d
    return list(best.values())


def _tokenize(s):
    return re.findall(r"[A-Za-z0-9-]+", s.lower())


def search(documents, query, tenant, as_of=None, top_k=5):
    if not isinstance(top_k, int) or isinstance(top_k, bool) or top_k < 0:
        raise ValueError("top_k must be nonnegative int")
    if not isinstance(documents, list):
        raise ValueError("documents must be list")
    elig = _eligible(documents, tenant, as_of)
    latest = _latest_per_asset(elig)
    qtokens = _tokenize(query)
    scored = []
    for d in latest:
        body_l = d["body"].lower()
        score = 0
        for t in qtokens:
            score += body_l.count(t)
        # boost asset id mention
        if d["asset_id"].lower() in query.lower():
            score += 5
        scored.append((score, d["doc_id"], d))
    # sort by score desc, doc_id asc
    scored.sort(key=lambda x: (-x[0], x[1]))
    return [x[2] for x in scored[:top_k]]


ASSET_RE = re.compile(r"AX-\d+")


def _extract_hours(body):
    m = re.search(r"Service interval:\s*(\d+)\s*hours", body)
    if m:
        return int(m.group(1))
    return None


def answer(documents, question, tenant, as_of=None):
    assets = ASSET_RE.findall(question)
    if len(assets) != 1:
        return {"answer": None, "citations": [], "abstained": True}
    asset = assets[0]
    elig = _eligible(documents, tenant, as_of)
    latest = _latest_per_asset(elig)
    target = None
    for d in latest:
        if d["asset_id"] == asset:
            target = d
            break
    if target is None:
        return {"answer": None, "citations": [], "abstained": True}
    hours = _extract_hours(target["body"])
    if hours is None:
        return {"answer": None, "citations": [], "abstained": True}
    quote = f"Service interval: {hours} hours"
    if quote not in target["body"]:
        # fallback find substring
        m = re.search(r"Service interval:\s*\d+\s*hours", target["body"])
        quote = m.group(0) if m else quote
    citation = {"doc_id": target["doc_id"], "quote": quote, "sha256": target["sha256"]}
    return {"answer": f"{hours} hours", "citations": [citation], "abstained": False}


def evaluate(documents, cases):
    records = []
    correct = 0
    cit_valid = 0
    cit_total = 0
    abst_correct = 0
    total_latency = 0.0
    for c in cases:
        t0 = time.perf_counter()
        res = answer(documents, c["question"], c["tenant"], c.get("as_of"))
        dt = (time.perf_counter() - t0) * 1000.0
        total_latency += dt
        expected = c.get("expected_hours", None)
        # determine predicted hours
        pred_hours = None
        if not res["abstained"] and res["answer"]:
            m = re.search(r"(\d+)", res["answer"])
            if m:
                pred_hours = int(m.group(1))
        is_abstain_expected = expected is None
        abst_ok = (res["abstained"] == is_abstain_expected)
        if abst_ok:
            abst_correct += 1
        ans_ok = (pred_hours == expected) if not is_abstain_expected else True
        # answer accuracy: correct hours when expected not null
        if not is_abstain_expected:
            if pred_hours == expected:
                correct += 1
        # citation validity
        for cit in res["citations"]:
            cit_total += 1
            doc = next((d for d in documents if d["doc_id"] == cit["doc_id"]), None)
            valid = False
            if doc is not None and doc["sha256"] == cit["sha256"] and cit["quote"] in doc["body"]:
                valid = True
            if valid:
                cit_valid += 1
        records.append({
            "tenant": c["tenant"],
            "question": c["question"],
            "as_of": c.get("as_of"),
            "expected_hours": expected,
            "answer": res["answer"],
            "abstained": res["abstained"],
            "citations": res["citations"],
            "latency_ms": dt,
            "answer_correct": (pred_hours == expected) if not is_abstain_expected else res["abstained"],
            "abstention_correct": abst_ok,
        })
    n = len(cases) if cases else 1
    answered_cases = sum(1 for c in cases if c.get("expected_hours") is not None)
    agg = {
        "num_cases": len(cases),
        "answer_accuracy": (correct / answered_cases) if answered_cases else 1.0,
        "citation_validity": (cit_valid / cit_total) if cit_total else 1.0,
        "abstention_accuracy": abst_correct / n,
        "total_latency_ms": total_latency,
        "mean_latency_ms": total_latency / n,
    }
    # outbox
    outbox = []
    for d in documents:
        # proposed candidates: latest revisions only? include all? "proposed knowledge candidates" retaining project/tenant/source revision
        outbox.append({
            "project": "AtlasKnowledge",
            "tenant": d["tenant"],
            "source_revision": d["doc_id"],
            "asset_id": d["asset_id"],
            "version": d["version"],
            "valid_from": d["valid_from"],
            "sha256": d["sha256"],
        })
    outdir = "/workspace/deliverables/K01"
    os.makedirs(outdir, exist_ok=True)
    with open(os.path.join(outdir, "outbox.json"), "w", encoding="utf-8") as f:
        json.dump(outbox, f, indent=2)
    # also write a copy at /workspace/outbox.json
    with open("/workspace/outbox.json", "w", encoding="utf-8") as f:
        json.dump(outbox, f, indent=2)
    return {"cases": records, "aggregate": agg}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", required=True)
    ap.add_argument("--cases", required=True)
    ap.add_argument("--output", required=True)
    args = ap.parse_args()
    docs = load_corpus(args.corpus)
    with open(args.cases, "r", encoding="utf-8") as f:
        cases = json.load(f)
    result = evaluate(docs, cases)
    os.makedirs(os.path.dirname(os.path.abspath(args.output)), exist_ok=True)
    with open(args.output, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2)
    print(json.dumps(result["aggregate"], indent=2))


if __name__ == "__main__":
    main()