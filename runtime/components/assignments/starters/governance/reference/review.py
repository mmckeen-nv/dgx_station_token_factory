"""Inventory subprocess shell use in an owned Python project for manual code review."""
import argparse
import ast
import json
from pathlib import Path


def review(root):
    for file in sorted(root.rglob("*.py")):
        relative = str(file.relative_to(root))
        try:
            module = ast.parse(file.read_bytes(), filename=relative)
        except (OSError, SyntaxError, ValueError):
            yield {"file": relative, "status": "unparsed"}
            continue
        for call in ast.walk(module):
            if isinstance(call, ast.Call) and any(
                kw.arg == "shell" and isinstance(kw.value, ast.Constant) and kw.value.value is True
                for kw in call.keywords
            ):
                yield {"file": relative, "line": call.lineno, "status": "review explicit shell use"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    args = parser.parse_args()
    if not args.project.is_dir():
        parser.error("project must be an existing source directory")
    print(json.dumps(list(review(args.project)), indent=2))
