"""Scope recurring native Desktop turns to the ongoing run, keeping tool calls paired."""
import hashlib
import json
from collections import deque
from threading import Lock

# Only remember fingerprints of real manual turns seen after commissioning.
# Reuse a turn only when Desktop supplies it in the same conversation history.
manual_turns = {kind:deque(maxlen=12) for kind in ("aec","cfd")}
manual_lock = Lock()


def fingerprint(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False).encode()).digest()


RULES = {
    "aec": ("Continue the original Cliff House design", "C:/AEC/current-cycle.cmd",
            "Read C:/AEC/brief.txt for the CAD tools. In a new cycle open its supplied Cliff-House-working.FCStd in visible FreeCAD. If absent copy the immutable C:/AEC/cliff_house_FREECAD_MASTER.FCStd to that path. Choose a substantive, clearly visible architectural improvement yourself. Show the initial and edited views in FreeCAD, save your changed FCStd inside this cycle folder, close and reopen it from disk via App.openDocument, and print a relevant geometric measurement from the reopened document. Use native receipts. Save your current plan in the cycle folder to continue it after a wakeup."),
    "cfd": ("Design and test distinct airfoil sections continuously", "bash /c/CFD/cfd-cycle.sh",
            "Read C:/CFD/brief.txt and C:/CFD/tools.txt for native tools and physics. Start a new airfoil investigation in the given cycle folder when empty. Design your own different section. Write your geometry source and coordinates, validate the mesh, launch one bounded SU2 CPU run under this folder, and inspect convergence and forces. For launch and presentation run bash /c/CFD/cfd-tools.sh solve <cfg> and bash /c/CFD/cfd-tools.sh show <baseline-volume> [candidate-volume] from Git Bash. Show the actual matched baseline immediately, then show baseline and your new candidate pressure fields in real ParaView. Save your plan and geometry in the cycle folder. Continue incomplete work. Use the reusable solver-verified NACA 0012 baseline if conditions match. A previous research program closing just ends that program."),
}


def prepare(body, kind):
    wake, command, task = RULES[kind]
    msgs = body["messages"]
    # Desktop sends its checkpoint as a single tool-free helper request.
    # The shared broker otherwise stops the summary at 4096 output tokens,
    # which Hermes rejects in full. Keep its ordinary turn budgets intact.
    if len(msgs) == 1 and not body.get("tools") and msgs[0].get("role") == "user":
        prompt = msgs[0].get("content")
        if (isinstance(prompt, str)
                and prompt.startswith("You are a summarization agent creating a context checkpoint.")
                and "Produce only the structured summary" in prompt[:1024]):
            if not (body.get("max_tokens") or body.get("max_completion_tokens")):
                body["max_tokens"] = 8192
            import re
            msgs[0] = dict(msgs[0], content=re.sub(
                r"(?m)^Target ~(\d+) tokens\.", lambda m: f"Target ~{min(3600, int(m[1]))} tokens.",
                prompt, count=1))
            print(f"{kind}: native desktop checkpoint requested", flush=True)
            return False
    # Apply only to this native scheduled commission. Leave interactive messages intact.
    users = [i for i,m in enumerate(msgs) if m.get("role") == "user"]
    if not users:
        return False
    start = users[-1]
    content = msgs[start].get("content")
    if not isinstance(content,str) or not content.startswith("[Heartbeat") or wake not in content:
        if start == len(msgs)-1 and content and not (isinstance(content,str) and content.startswith("[Heartbeat")):
            key=fingerprint(content)
            with manual_lock:
                if key not in manual_turns[kind]:
                    manual_turns[kind].append(key)
        return False
    guide = (f"Operate the visible {kind.upper()} project for this wakeup. Your first terminal action is {command}. "
             "It returns the current work directory and phase. In cooldown leave the last verified view up and finish this turn. "
             "In work, inspect only the current folder and your live application. Show visible checkpoints as you work. "
             "The current cycle and this instruction supersede the legacy numbered runs. " + task)
    # Each native wake rehydrates from its current on-disk plan and application.
    # Preserve every tool response and assistant call from the CURRENT wake.
    prefix = [m for m in msgs[:start] if m.get("role") in ("system","developer")]
    with manual_lock:
        allowed=set(manual_turns[kind])
    directions=[m for m in msgs[:start] if m.get("role")=="user" and fingerprint(m.get("content")) in allowed]
    if directions:
        guide += " Preserve the operator's directions in this conversation, including any requested hold. A hold takes precedence over a heartbeat."
    msgs[:] = prefix + directions + [dict(msgs[start],content=guide)] + msgs[start+1:]
    if len(msgs) == len(prefix)+1 and body.get("tool_choice","auto")=="auto" and any(t.get("function",{}).get("name")=="terminal" for t in body.get("tools",[])):
        body["tool_choice"]={"type":"function","function":{"name":"terminal"}}
    return True


def fit_conversation(body, limit):
    """Drop whole oldest conversation turns only for payloads exceeding the socket limit."""
    def encoded_size(value):
        return len(json.dumps(value,separators=(",",":"),ensure_ascii=False).encode("utf-8"))

    if encoded_size(body) < limit:
        return
    msgs=body["messages"]
    fixed=[m for m in msgs if m.get("role") in ("system","developer")]
    turns=[]
    for m in msgs:
        role=m.get("role")
        if role in ("system","developer"):
            continue
        if role=="user":
            turns.append([])
        if turns:
            turns[-1].append(m)
    if not turns:
        return
    # Keep the complete live operator message and its assistant/tool exchanges.
    # Include contiguous prior turns while they still fit, without orphaning tool responses.
    budget=limit-encoded_size(dict(body,messages=fixed))-64
    first=len(turns)-1
    budget-=encoded_size(turns[first])
    while first>0:
        size=encoded_size(turns[first-1])
        if size>budget:
            break
        first-=1
        budget-=size
    body["messages"]=fixed+[m for turn in turns[first:] for m in turn]


def fit_aec_context(body):
    """Keep the latest complete turns within the station's 128K routing budget."""
    import urllib.request

    messages = body["messages"]
    if len(json.dumps(body, ensure_ascii=False).encode()) < 94000:
        return
    # Leave room for the requested completion and the station's routing instructions.
    output = body.get("max_completion_tokens") or body.get("max_tokens") or 4096
    budget = 131072 - min(output, 8192) - 2048

    # The local tokenizer can still be warming up while Switchyard is serving
    # remote replies. Retry only the idempotent token count, never a tool call.
    import time
    import urllib.error
    deadline = time.monotonic() + 90

    def count(candidate):
        query = {"model": "glm-5.3-flash-nvfp4", "messages": candidate, "add_generation_prompt": True}
        if "tools" in body:
            query["tools"] = body["tools"]
        req = urllib.request.Request("http://__DGX_LOOPBACK__:18110/tokenize", data=json.dumps(query).encode(),
                                     headers={"Content-Type": "application/json"})
        delay = 1
        while True:
            try:
                with urllib.request.urlopen(req, timeout=12) as response:
                    return json.load(response)["count"]
            except urllib.error.HTTPError as exc:
                if exc.code not in (502, 503, 504):
                    raise
                exc.close()
            except (ConnectionError, TimeoutError, urllib.error.URLError):
                pass
            # The caller maps a generic OSError to 503. A raw ConnectionResetError
            # would instead be mistaken for a disconnect from the guest.
            if time.monotonic() + delay >= deadline:
                raise OSError("Station tokenizer unavailable during startup")
            time.sleep(delay)
            delay = min(delay * 2, 5)

    original = count(messages)
    if original <= budget:
        return
    fixed = [m for m in messages if m["role"] in ("system", "developer")]
    turns = []
    for message in messages:
        if message["role"] == "user":
            turns.append([])
        if turns and message["role"] not in ("system", "developer"):
            turns[-1].append(message)
    if not turns:
        raise OverflowError("AEC instructions exceed the station context limit")
    # Halve only the historical turn count until there is room. Keep the current
    # user request and all of its tool calls/results together, including on retries.
    while turns:
        if len(turns) > 1:
            turns = turns[len(turns) // 2:]
        candidate = fixed + [m for turn in turns for m in turn]
        size = count(candidate)
        if size <= budget:
            body["messages"] = candidate
            print(f"AEC context fitted: {original} to {size} prompt tokens", flush=True)
            return
        if len(turns) == 1:
            raise OverflowError("The current AEC turn alone exceeds the station context budget")
