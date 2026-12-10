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
    "Reuse prior reads while valid; inspect changed ranges, diffs, and relevant test output. "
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
    ident, sep, rest = content.partition(IDENTITY_END)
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
    return fixed + '\n' + ident + ' worker. This is turn ' + turn[1] + '.'


def prepare(worker, body):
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
