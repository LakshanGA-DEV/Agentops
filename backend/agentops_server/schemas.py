"""JSON Schema checks that never leave the process.

Left to its defaults, jsonschema downloads any web address found in "$ref". Users write these schemas, so that
would let them make the server request internal addresses. Only references inside the same schema are allowed.
"""

from __future__ import annotations

from typing import Any

import jsonschema
from referencing import Registry


def _outside_reference(node: Any) -> str | None:
    if isinstance(node, dict):
        for key in ("$ref", "$dynamicRef"):
            if isinstance(node.get(key), str) and not node[key].startswith("#"):
                return str(node[key])
        node = list(node.values())
    if isinstance(node, list):
        return next((found for item in node if (found := _outside_reference(item))), None)
    return None


def problem(schema: Any) -> str | None:
    """Why this schema cannot be used, or None when it can."""
    try:
        jsonschema.Draft202012Validator.check_schema(schema)
    except jsonschema.SchemaError as exc:
        return exc.message[:200]
    if reference := _outside_reference(schema):
        return f"Only local references (starting with '#') are allowed, not '{reference[:100]}'"
    return None


def validator(schema: Any) -> jsonschema.Draft202012Validator:
    """A validator with an empty registry, so that nothing is ever fetched, even for a schema stored earlier."""
    return jsonschema.Draft202012Validator(schema, registry=Registry())
