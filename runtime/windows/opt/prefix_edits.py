"""Windows Station local GLM request shaping. Preserve the task, history and available tools."""
import hashlib
import re

# Only the Station supervisor's known commissioning template may be rearranged.
COMMISSION_HASH = 'cf17e4fb305fa59b5c6a099d58ae8cebd1730f0002871937fb9b9dc2f126c824'
TURN = re.compile(r' This is turn ([0-9]+)\. ')
IDENTITY_END = ' worker. You are now running on Windows DGX Station'
EDIT_GUIDANCE = (
    "When modifying existing source, read the relevant lines and use your available edit or patch "
    "tool for the smallest complete change. If a new revision file is required, copy the preceding "
    "version locally and patch the copy. For shell-only edits, check the expected text before replacing it. "
    "Reuse prior reads while valid. For large logs and files, search first and read bounded sections. "
    "Inspect changed ranges, diffs, and relevant test output. "
    "Create new files or regenerate native CAD, simulation and build outputs when required. "
    "Run the assignment's checks and inspect the resulting change before reporting success."
)
WRITE_HINT = (
    "Use this tool for new text files or an intentional complete replacement. "
    "For changes to existing source use the edit/patch tool with the exact changed range. "
    "If the range does not match, reread it and retry. For a new numbered version of existing "
    "source, copy it locally first, then patch the copy. Native generated artifacts and complete "
    "handoff records may be regenerated normally."
)
PATCH_TOOLS = {'apply_patch', 'edit', 'patch', 'edit_file', 'multiedit'}
EDITORS = {'apply_patch', 'edit', 'patch', 'edit_file', 'write', 'write_file', 'multiedit'}


def stable_commission(content, worker):
    if not isinstance(content, str) or not content.startswith(f'You are {worker}, the '):
        return content
    # The cycle supervisor appends live completion instructions. Authenticate
    # only the fixed commission and preserve the whole variable suffix verbatim.
    base, marker_run, run = content.partition("\nCurrent workload run ")
    ident, sep, rest = base.partition(IDENTITY_END)
    if not sep:
        return content
    turns = list(TURN.finditer(rest))
    if len(turns) != 1:
        return content
    turn = turns[0]
    fixed = 'You are now running on Windows DGX Station' + rest[:turn.start()] + ' ' + rest[turn.end():]
    # The supervisor repeats the ID in its manifest instructions. Normalize that
    # single known field only for signature verification, keeping its real value in the prompt.
    marker = f"with worker='{worker}', task='job-900001'"
    if fixed.count(marker) != 1:
        return content
    signature_text = fixed.replace(marker, "with worker='sample', task='job-900001'")
    if hashlib.sha256(signature_text.encode()).hexdigest() != COMMISSION_HASH:
        return content
    return fixed + '\n' + ident + ' worker. This is turn ' + turn[1] + '.' + marker_run + run


def compact_repeated_reads(body):
    """Reuse exact read results within one prompt, retaining every tool exchange."""
    messages = body.get("messages")
    if not isinstance(messages, list):
        return 0, 0
    reads, first = {}, {}
    count = saved = 0
    current = len(messages)
    while current and isinstance(messages[current-1], dict) and messages[current-1].get("role") == "tool":
        current -= 1
    for i, msg in enumerate(messages[:current]):
        if not isinstance(msg, dict):
            continue
        if msg.get("role") == "assistant":
            for call in msg.get("tool_calls") or []:
                if not isinstance(call, dict) or not isinstance(call.get("function"), dict):
                    continue
                fn = call["function"]
                cid = call.get("id")
                if not isinstance(cid, str) or not cid:
                    continue
                reads.pop(cid, None)
                if str(fn.get("name")).lower() in ("read", "read_file", "readfile", "view_file", "get_file_contents"):
                    reads[cid] = (fn["name"], str(fn.get("arguments", "")))
        if msg.get("role") != "tool" or msg.get("is_error") or msg.get("isError") or msg.get("error"):
            continue
        cid, text = msg.get("tool_call_id"), msg.get("content")
        # Some clients use OpenAI text parts, even for a single file.
        block = None
        if isinstance(text, list) and len(text)==1 and isinstance(text[0], dict) and text[0].get("type")=="text":
            block, text = text[0], text[0].get("text")
        if not isinstance(cid, str) or cid not in reads or not isinstance(text, str) or len(text) < 2048:
            continue
        key = (reads[cid], text)
        if key not in first:
            first[key] = cid
            continue
        # The first copy is still in this exact model input. Keep the current
        # result verbatim, and never abbreviate images, errors or command output.
        if first[key] == cid:
            continue
        marker = f"[Identical read result. Full content in earlier tool response {first[key]}.]"
        messages[i] = {**msg, "content": [{**block, "text": marker}] if block else marker}
        count += 1
        saved += len(text) - len(marker)
    return count, saved


def prepare(worker, body):
    count, saved = compact_repeated_reads(body)
    return {**_prepare_tools(worker, body), "prepared": True,
            "repeated_reads": count, "saved_chars": saved}


def _prepare_tools(worker, body):
    tools = body.get('tools')
    if not isinstance(tools, list) or not tools:
        return {}
    names = []
    for tool in tools:
        if not isinstance(tool, dict) or tool.get('type') != 'function' or set(tool) != {'type', 'function'}:
            return {}
        fn = tool['function']
        if not isinstance(fn, dict) or not isinstance(fn.get('name'), str):
            return {}
        names.append(fn['name'])
    if len(set(names)) != len(names):
        return {}
    # The GLM template renders the tool array before any messages and iterates
    # each function descriptor in insertion order. Preserve schema property order,
    # enum order, explicit tool choice, and provider-specific tool semantics.
    vanilla = all(set(t['function']) <= {'name', 'description', 'parameters', 'strict'}
                  for t in tools)
    reordered = False
    if vanilla:
        def canonical(t):
            f = t['function']
            return {'type': 'function', 'function': {
                k: f[k] for k in ('name', 'description', 'parameters', 'strict') if k in f}}
        normalized = [canonical(t) for t in sorted(tools, key=lambda t: t['function']['name'])]
        reordered = names != sorted(names) or any(
            list(t['function']) != list(canonical(t)['function']) for t in tools)
        if PATCH_TOOLS.intersection(names):
            for tool in normalized:
                fn = tool['function']
                description = fn.get('description', '')
                if fn['name'] in ('write','write_file') and isinstance(description, str) and WRITE_HINT not in description:
                    # New descriptor dict from canonical(); keep client's schema and tool name.
                    fn['description'] = (description + '\n\n' + WRITE_HINT).strip()
                    tool['function'] = {k: fn[k] for k in ('name','description','parameters','strict') if k in fn}
        body['tools'] = normalized

    messages = body.get('messages')
    if not isinstance(messages, list) or not messages:
        return {'tool_order_changed': reordered}
    relocated = False
    for i, msg in enumerate(messages):
        if not isinstance(msg, dict) or msg.get('role') != 'user':
            continue
        content = msg.get('content')
        if isinstance(content, list):
            stable = [
                {**part, 'text': stable_commission(part['text'], worker)}
                if isinstance(part, dict) and part.get('type') == 'text' and isinstance(part.get('text'), str)
                else part for part in content
            ]
        else:
            stable = stable_commission(content, worker)
        if stable != content:
            messages[i] = {**msg, 'content': stable}
            relocated = True
        break

    # Administrative/summarization calls and desktop-only tools retain their own prompts.
    guide = any(n.lower() in EDITORS for n in names)
    if guide:
        first = messages[0]
        if first.get('role') == 'system' and isinstance(first.get('content'), str):
            if not first['content'].startswith(EDIT_GUIDANCE):
                messages[0] = {**first, 'content': EDIT_GUIDANCE + '\n\n' + first['content']}
        elif first.get('role') == 'system' and isinstance(first.get('content'), list):
            parts = first['content']
            guide_part = {'type': 'text', 'text': EDIT_GUIDANCE}
            if not parts or parts[0] != guide_part:
                messages[0] = {**first, 'content': [guide_part, *parts]}
        elif first.get('role') not in ('system','developer'):
            messages.insert(0, {'role':'system', 'content':EDIT_GUIDANCE})
        else:
            guide = False
    return {'tool_order_changed':reordered, 'commission_tail':relocated, 'edit_guidance':guide}
