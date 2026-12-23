"""
Check and compile the app's frontend into the package, when the tools to do so are present.

The compiled MCP App view under `src/audio_production/capabilities/app/static/view/` and the browser host page under
`src/audio_production/capabilities/app/static/host/` are committed, so the tool installs and runs with no Node anywhere.
Node and pnpm are needed only to change the frontend; without them this script says so and exits 0, so
`prek run --all-files` passes for a Python-only contributor.

Arguments name the steps to run, so each precommit hook runs one; with none it runs all. `types` writes
`app/src/connection/api.gen.ts` from the tools the view calls and needs no Node. Every other step is a script of
`app/package.json`.
"""

import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
from typing import Any

from pydantic import BaseModel, ValidationError
from pydantic.json_schema import models_json_schema

from audio_production.capabilities.app.view_tools import VIEW_TOOLS

APP = Path(__file__).parent / "app"
TYPES = APP / "src" / "connection" / "api.gen.ts"
TYPES_STEP = "types"
ALL_STEPS = [TYPES_STEP, "lint", "format", "typecheck", "build", "build:view"]


def main() -> None:
    steps = sys.argv[1:] or ALL_STEPS
    if TYPES_STEP in steps:
        TYPES.write_text(app_types(), encoding="utf-8", newline="\n")
    scripts = [step for step in steps if step != TYPES_STEP]
    if not scripts:
        return
    pnpm = shutil.which("pnpm")
    if pnpm is None:
        print(
            "pnpm not found; using the committed app build. "
            "Install Node 22+ and pnpm only to change the frontend (see CONTRIBUTING.md)."
        )
        return
    for script in ("install --frozen-lockfile", *scripts):
        subprocess.run([pnpm, "--dir", str(APP), *script.split()], check=True)


def app_types() -> str:
    """The view's TypeScript for the tools it calls: every model they take or return, the defaults of those that have
    them, and what each tool takes and returns."""
    arguments = {each.arguments for each in VIEW_TOOLS}
    results = sorted({each.result for each in VIEW_TOOLS}, key=lambda model: model.__name__)
    models = sorted(arguments | set(results), key=lambda model: model.__name__)
    _, schema = models_json_schema([(model, "validation") for model in models])
    lines = [
        "// Written by `uv run build-app.py types` from the tools the view calls, in",
        "// src/audio_production/capabilities/app/view_tools.py. Change them there, not here.",
    ]
    taken = {model.__name__ for model in arguments}
    for name, definition in sorted(schema["$defs"].items()):
        lines += ["", *_definition(name, definition, optional=name in taken)]
    for model in results:
        lines += _default(model)
    lines += ["", "/** Each tool the view calls: what it takes, and what it returns. */", "export type ViewTools = {"]
    for each in VIEW_TOOLS:
        lines.append(f"  {each.tool.name}: {{ arguments: {each.arguments.__name__}; result: {each.result.__name__} }};")
    return "\n".join([*lines, "};", ""])


def _definition(name: str, definition: dict[str, Any], optional: bool) -> list[str]:
    """One model as a TypeScript type. A result always has every field, so only what a tool takes has optional ones."""
    lines = _comment(definition, "")
    properties = definition.get("properties")
    if properties is None:
        return [*lines, f"export type {name} = {_type(definition)};"]
    if not properties:
        return [*lines, f"export type {name} = Record<string, never>;"]
    required = definition.get("required", [])
    lines.append(f"export type {name} = {{")
    for field, schema in properties.items():
        mark = "?" if optional and field not in required else ""
        lines += [*_comment(schema, "  "), f"  {field}{mark}: {_type(schema)};"]
    return [*lines, "};"]


def _default(model: type[BaseModel]) -> list[str]:
    """What a model is with nothing given, for the view to show until it has read one; none when it needs a field."""
    try:
        default = model().model_dump_json(indent=2)
    except ValidationError:
        return []
    constant = re.sub(r"(?<!^)(?=[A-Z])", "_", model.__name__).upper()
    return [
        "",
        f"/** `{model.__name__}()` in Python. */",
        f"export const DEFAULT_{constant}: {model.__name__} = {default};",
    ]


def _comment(schema: dict[str, Any], indent: str) -> list[str]:
    description = schema.get("description")
    return [f"{indent}/** {' '.join(description.split())} */"] if description else []


def _type(schema: dict[str, Any]) -> str:
    """A JSON Schema as pydantic writes it, as a TypeScript type."""
    if "$ref" in schema:
        return schema["$ref"].rsplit("/", 1)[-1]
    for union in ("anyOf", "oneOf"):
        if union in schema:
            return " | ".join(_type(each) for each in schema[union])
    if "enum" in schema:
        return " | ".join(json.dumps(value) for value in schema["enum"])
    if "const" in schema:
        return json.dumps(schema["const"])
    kind = schema.get("type")
    if kind in ("string", "boolean", "null"):
        return kind
    if kind in ("integer", "number"):
        return "number"
    if kind == "array" and "prefixItems" in schema:
        return f"[{', '.join(_type(each) for each in schema['prefixItems'])}]"
    if kind == "array" and "items" in schema:
        items = _type(schema["items"])
        return f"({items})[]" if " | " in items else f"{items}[]"
    if kind == "object" and isinstance(schema.get("additionalProperties"), dict):
        return f"Record<string, {_type(schema['additionalProperties'])}>"
    if kind == "object" and schema.get("additionalProperties") is True:
        return "Record<string, unknown>"
    raise SystemExit(
        f"build-app.py cannot write this JSON Schema as a TypeScript type: {json.dumps(schema)}. Add its shape to "
        "`_type`, or change the model in view_tools.py or schemas.py to one it writes."
    )


if __name__ == "__main__":
    main()
