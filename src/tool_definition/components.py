"""Keep only reachable OpenAPI schemas, conservatively retaining ambiguous references."""

from collections.abc import Iterator
from copy import deepcopy


def _objects(node: object) -> Iterator[dict]:
    if isinstance(node, dict):
        yield node
        for child in node.values():
            yield from _objects(child)
    elif isinstance(node, list):
        for child in node:
            yield from _objects(child)


def compact_components(components: dict, operation: dict) -> dict:
    """Preserve non-schema components and follow transitive and recursive JSON pointers."""
    schemas = components.get("schemas")
    if not isinstance(schemas, dict):
        return deepcopy(components)
    other = {key: value for key, value in components.items() if key != "schemas"}
    pending = [operation, other]
    selected = {}
    while pending:
        for node in _objects(pending.pop()):
            if any(key in node for key in ("discriminator", "$dynamicRef", "$recursiveRef", "$id")):
                return deepcopy(components)
            ref = node.get("$ref")
            if ref == "#/components/schemas" or ref == "#/components":
                return deepcopy(components)
            if not isinstance(ref, str) or not ref.startswith("#/components/schemas/"):
                continue
            name = ref.split("/")[3].replace("~1", "/").replace("~0", "~")
            if name not in selected and name in schemas:
                selected[name] = schemas[name]
                pending.append(schemas[name])
    return deepcopy({**other, "schemas": selected})
