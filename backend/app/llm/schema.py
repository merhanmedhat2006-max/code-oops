"""Derive a Gemini-compatible response schema FROM an existing Pydantic model (single source of truth).

The Gemini API rejects some JSON-Schema keywords Pydantic emits (`default`, `title`, `$ref`, `anyOf` with null,
...), so passing the model class directly fails. This converts `model.model_json_schema()` into the subset
Gemini accepts. Pydantic still performs the real validation afterwards.
"""
from typing import Any, Dict

from google.genai import types

_TYPE = {"string": "STRING", "number": "NUMBER", "integer": "INTEGER", "boolean": "BOOLEAN",
         "array": "ARRAY", "object": "OBJECT"}
_KEEP = {"description", "enum", "required", "minimum", "maximum"}


def _convert(node: Dict[str, Any], defs: Dict[str, Any]) -> Dict[str, Any]:
    if "$ref" in node:
        return _convert(defs[node["$ref"].split("/")[-1]], defs)

    if "anyOf" in node:   # Optional[X] -> X + nullable
        branches = [b for b in node["anyOf"] if b.get("type") != "null"]
        out = _convert(branches[0], defs) if branches else {"type": "STRING"}
        if len(branches) != len(node["anyOf"]):
            out["nullable"] = True
        if "description" in node:
            out["description"] = node["description"]
        return out

    out: Dict[str, Any] = {}
    if "allOf" in node and len(node["allOf"]) == 1:
        out = _convert(node["allOf"][0], defs)
    t = node.get("type")
    if t:
        out["type"] = _TYPE[t]
    for k in _KEEP:
        if k in node:
            out[k] = node[k]
    if "properties" in node:
        out["properties"] = {name: _convert(sub, defs) for name, sub in node["properties"].items()}
        # Optional fields are nullable and must not be forced: only keep truly required ones.
    if "items" in node:
        out["items"] = _convert(node["items"], defs)
    return out


def gemini_schema(model_cls) -> types.Schema:
    raw = model_cls.model_json_schema()
    return types.Schema.model_validate(_convert(raw, raw.get("$defs", {})))
