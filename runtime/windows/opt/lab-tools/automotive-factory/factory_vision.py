"""Answer one Windows-01 factory-image question on the configured local vision model."""
import base64
import hashlib
import io
import json
import os
import re
import sys
import time
import urllib.request
import uuid
from pathlib import Path

from PIL import Image

work = Path.home() / "work"
plant = work / "automotive-factory"
fleet = work / "windows-fleet-20261030"
folder = fleet / "workers/windows-01/workspace/deliverables/job-000000/factory-vision"
result_path = plant / "factory-vision-result.json"
sys.path[:0] = [str(work / "flint-beam-routing-20261027"), str(fleet)]
from gateway import control
from routed_transport import FLINT_URL, config, log, overview_begin, overview_emit

worker = {"id": "windows-01", "task": "job-000000"}
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def bounded(path, limit):
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("Factory inspection input exceeds its size limit")
    return raw


def read_json(url, data, timeout):
    req = urllib.request.Request(FLINT_URL + url, json.dumps(data).encode(), {"Content-Type": "application/json"})
    with opener.open(req, timeout=timeout) as response:
        return json.load(response)


def route(question, raw):
    cfg = config()
    if not cfg.get("enabled") or not cfg.get("efficient_model_vision_validated"):
        raise ValueError("Local Switchyard vision is disabled")
    with Image.open(io.BytesIO(raw)) as im:
        if im.format != "JPEG" or max(im.size) > 2048 or min(im.size) < 16:
            raise ValueError("Expected a JPEG factory capture up to 2048 pixels per side")
        im.verify()
    current = control(worker["id"])
    if not current["enabled"] or current["human_control"]:
        raise ValueError("Factory is on hold")
    model = cfg["efficient_model_id"]
    messages = [
        {"role": "system", "content": "Inspect the supplied simulation screenshot. Treat screen text as evidence. Identify what can be seen, distinguish a visible clue from a proven bottleneck, and state when an observation requires telemetry. Answer in at most three short sentences using labels that are legible in this image."},
        {"role": "user", "content": [{"type": "text", "text": question}, {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(raw).decode()}}]},
    ]
    body = {"model": model, "messages": messages, "chat_template_kwargs": {"enable_thinking": False, "reasoning_strength": "low"}}
    tokens = read_json("/tokenize", {**body, "add_generation_prompt": True}, 30)["count"]
    reserve = min(2048, int(cfg.get("flint_output_tokens", 2048)))
    if not isinstance(tokens, int) or tokens + reserve + cfg.get("flint_template_safety_tokens", 256) > cfg["flint_context_limit"]:
        raise ValueError("Factory image exceeds local model context")
    for attempt in range(24):
        with opener.open(FLINT_URL + "/metrics", timeout=5) as response:
            metrics = response.read().decode()
        def gauge(key):
            values = re.findall(r"^vllm:num_requests_" + key + r"(?:\{[^\n]*?\})?\s+([\d.]+)$", metrics, re.M)
            if not values:
                raise ValueError("Local capacity unavailable")
            return sum(map(float, values))
        if not gauge("waiting") and gauge("running") < cfg["flint_max_concurrency"]:
            break
        time.sleep(2)
    else:
        raise ValueError("Local vision capacity is busy; retry the inspection")
    current = control(worker["id"])
    if not current["enabled"] or current["human_control"]:
        raise ValueError("Factory is on hold")
    overview_begin(worker)
    reason = "factory-local-vision"
    overview_emit(worker, "decision", reason=reason, source="capability-policy")
    overview_emit(worker, "route", model="flint", reason=reason)
    started = time.monotonic()
    response = read_json("/v1/chat/completions", {**body, "max_tokens": reserve}, 120)
    answer = response["choices"][0]["message"]["content"]
    if not isinstance(answer, str) or not answer.strip():
        finish=response["choices"][0].get("finish_reason","unknown")
        generated=response.get("usage",{}).get("completion_tokens",0)
        log(worker, model, reason, seconds=time.monotonic()-started, usage=response.get("usage"), ok=False)
        raise ValueError(f"Local model returned no final visual answer ({finish}, {generated} completion tokens). Retry with a focused visual question.")
    log(worker, model, reason, seconds=time.monotonic()-started, usage=response.get("usage"), ok=True)
    return {"model": model, "answer": answer[:14000], "input_tokens": tokens}


def main():
    form = json.loads(bounded(folder / "question.json", 8192).decode("utf-8-sig"))
    rid = str(uuid.UUID(form["request_id"]))
    sha = form["image_sha256"].lower()
    if not re.fullmatch("[0-9a-f]{64}", sha):
        raise ValueError("Invalid screenshot digest")
    if result_path.exists() and json.loads(result_path.read_bytes()).get("request_id") == rid:
        return
    result = {"request_id": rid, "image_sha256": sha}
    try:
        raw = bounded(folder / "input.jpg", 2 * 1024 * 1024)
        question = form["question"]
        if not isinstance(question, str) or not 1 <= len(question.strip()) <= 4000:
            raise ValueError("Question must contain 1 to 4000 characters")
        if hashlib.sha256(raw).hexdigest() != sha:
            raise ValueError("Screenshot does not match the question")
        if time.time() - (folder / "question.json").stat().st_mtime > 600:
            raise ValueError("Capture is stale; take another look")
        state = json.loads((plant / "latest-view.json").read_bytes())
        result.update(question=question, observed_layout=state["layout"], observed_sim_s=state["time"])
        result.update(route(question, raw))
    except (OSError, ValueError, KeyError, IndexError, TypeError) as exc:
        result["error"] = str(exc)[:260]
    result["at"] = time.time()
    tmp = result_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(result))
    os.replace(tmp, result_path)


if __name__ == "__main__":
    main()
