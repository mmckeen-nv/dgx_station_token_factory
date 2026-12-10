"""Apply only to the two dedicated native guest gateways, preserving their auth and routing."""
from pathlib import Path
import sys

def patch(source, kind):
    source = patch_socket_budget(source, kind)
    if kind != "aec" or "from desktop_turn import fit_aec_context" in source:
        return source
    anchor = "            fit_conversation(body, MAX)"
    if source.count(anchor) != 1:
        raise RuntimeError("Unknown AEC context budget")
    return source.replace("from desktop_turn import fit_conversation",
                          "from desktop_turn import fit_aec_context\nfrom desktop_turn import fit_conversation", 1).replace(
        anchor, anchor + "\n            try:\n                fit_aec_context(body)\n            except OverflowError as exc:\n                return self.reply(413, {'error': {'message': str(exc)}})", 1)


def patch_socket_budget(source, kind):
    if "from desktop_turn import fit_conversation" in source:
        return source
    if "from desktop_turn import prepare as prepare_native_cycle" in source:
        return add_socket_budget(source)
    if 'if not 0<size<MAX:' not in source or "            messages=body['messages']" not in source:
        raise RuntimeError("Unrecognized guest gateway")
    source = source.replace("import hmac","from desktop_turn import prepare as prepare_native_cycle\nimport hmac",1)
    source = source.replace("if not 0<size<MAX:","if not 0<size<16*1024*1024:",1)
    source = source.replace("            prepare_design_turn(body)\n","")
    return add_socket_budget(source.replace("            messages=body['messages']",f"            prepare_native_cycle(body, '{kind}')\n            messages=body['messages']",1))


def add_socket_budget(source):
    source=source.replace("from desktop_turn import prepare as prepare_native_cycle","from desktop_turn import fit_conversation, prepare as prepare_native_cycle",1)
    anchor="            raw=json.dumps(body"
    if anchor not in source:
        raise RuntimeError("Missing socket serialization")
    return source.replace(anchor,"            fit_conversation(body, MAX)\n"+anchor,1)

if __name__ == "__main__":
    path=Path(sys.argv[1])
    path.write_text(patch(path.read_text(),sys.argv[2]))
