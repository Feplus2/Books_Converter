"""Project the BCA tool registry contract onto MCP tool definitions.

The registry declares parameters with a small vocabulary of its own
(``"type": "str"``, ``"list[int]"``, ``"list[{id, set, evidence?}]"`` ...). MCP
needs a JSON Schema for every tool, so this module maps that vocabulary without
inventing constraints:

- scalar and scalar-list tokens map 1:1;
- tokens that only describe a shape (a bare ``list`` or ``list[{...}]``) keep the
  registry description verbatim and are marked ``x-bca-schema-loose`` so nobody
  can mistake an open object for a validated one. Field names are recovered from
  the declared token; their types are not declared at all, so they stay open.

Names and summaries come from :meth:`ToolSpec.brief` (the public contract); the
schema comes from :meth:`ToolSpec.describe` parameters. No validation happens
here — ``bca.registry.validate_params`` stays the single validator.
"""

from __future__ import annotations

import re

SCALARS = {"str": "string", "int": "integer", "bool": "boolean", "float": "number"}

SCALAR_LISTS = {"list[int]": "integer", "list[str]": "string", "list[float]": "number"}

OBJECT_LIST = re.compile(r"^list\[\{(?P<fields>[^{}]*)\}\]$")

LOOSE_FLAG = "x-bca-schema-loose"
TYPE_ANNOTATION = "x-bca-type"
FIELD_ANNOTATION = "x-bca-schema-fields"


def _field_names(token: str) -> list[str]:
    """``list[{id, set, evidence?}]`` -> ``["id", "set", "evidence"]``."""
    match = OBJECT_LIST.match(token)
    if match is None:
        return []
    return [
        name.rstrip("?").strip()
        for name in match.group("fields").split(",")
        if name.strip()
    ]


def param_schema(meta: dict) -> dict:
    """JSON Schema fragment for one registry parameter declaration."""
    token = meta.get("type")
    built: dict = {}
    loose = False

    if token in SCALARS:
        built["type"] = SCALARS[token]
    elif token in SCALAR_LISTS:
        built["type"] = "array"
        built["items"] = {"type": SCALAR_LISTS[token]}
    elif token == "list":
        built["type"] = "array"
        built["items"] = {}
        loose = True
    elif token == 'list[dict]':
        built['type'] = 'array'
        built['items'] = {'type': 'object'}
        loose = True  # Object fields remain owned by the BCA evidence contract.
    elif token == 'dict':
        built['type'] = 'object'
        loose = True  # The called tool validates the page-evidence object.
    elif isinstance(token, str) and OBJECT_LIST.match(token):
        names = _field_names(token)
        built["type"] = "array"
        built["items"] = {"type": "object", "properties": {name: {} for name in names}}
        built[FIELD_ANNOTATION] = names
        loose = True
    else:
        # A token this adapter does not know: say so instead of guessing a shape.
        loose = True

    if "enum" in meta:
        built["enum"] = list(meta["enum"])
    if "default" in meta:
        built["default"] = meta["default"]
    if meta.get("desc"):
        built["description"] = meta["desc"]
    built[TYPE_ANNOTATION] = token
    if loose:
        built[LOOSE_FLAG] = True
    return built


def tool_schema(spec) -> dict:
    """Full ``inputSchema`` for one :class:`bca.registry.ToolSpec`."""
    properties = {name: param_schema(meta or {}) for name, meta in spec.params.items()}
    required = [name for name, meta in spec.params.items() if (meta or {}).get("required")]
    return {
        "type": "object",
        "properties": properties,
        "required": required,
        "additionalProperties": False,
    }


def tool_entry(spec) -> dict:
    """``tools/list`` entry: brief name/summary plus the complete input schema."""
    brief = spec.brief()
    return {
        "name": brief["name"],
        "description": brief["summary"],
        "tags": list(brief["tags"]),
        "inputSchema": tool_schema(spec),
    }
