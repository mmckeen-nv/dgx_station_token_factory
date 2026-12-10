"""Request-only projection of older oversized tool reads for the automotive worker."""
import json
from pathlib import Path
from time import time

def project(request, approx_tokens):
    messages = request.get("messages")
    if not isinstance(messages, list):
        return
    before = sum(len(json.dumps(m,ensure_ascii=False)) for m in messages)
    if before < 210000 and (approx_tokens or 0) < 65000:
        return
    saved = 0
    rendered = []
    for index, msg in enumerate(messages):
        text = msg.get("content")
        if msg.get("role") != "tool" or not isinstance(text, str):
            rendered.append(msg)
            continue
        limit = 4000 if index < len(messages)-3 else 12000
        if len(text) <= limit:
            rendered.append(msg)
            continue
        saved += len(text) - limit
        rendered.append({**msg, "content":text[:limit*3//4] +
            "\n[Middle of oversized tool result elided from this request. Native session and files retain the complete output; inspect exact fields or line ranges if needed.]\n" +
            text[-limit//4:]})
    if saved:
        request["messages"] = rendered
        try:
            Path("/home/worker/factory-state/factory-request-projection.json").write_text(json.dumps({
                "at":time(),"removed_characters":saved,"input_characters_before":before,
                "estimated_input_tokens_before":approx_tokens}),encoding="utf-8")
        except OSError:
            pass
