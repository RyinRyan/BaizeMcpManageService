"""Extract platform-managed header references without exposing their values."""

import re
from copy import deepcopy


def public_spec(document) -> tuple[dict, dict]:
    """Return a public OpenAPI document and its header-to-secret references."""
    spec = deepcopy(document)
    managed = {}
    for item in spec["paths"].values():
        for method, operation in item.items():
            if method not in {"get", "put", "post", "delete", "patch", "head", "options", "trace"}:
                continue
            selected = {}
            for parameter in [*item.get("parameters", []), *operation.get("parameters", [])]:
                obj = parameter
                if "$ref" in parameter:
                    ref = parameter["$ref"]
                    if not ref.startswith("#/components/parameters/"):
                        raise ValueError("unsupported parameter reference")
                    key = ref.rsplit("/", 1)[-1].replace("~1", "/").replace("~0", "~")
                    obj = spec.get("components", {}).get("parameters", {}).get(key)
                if not isinstance(obj, dict) or not isinstance(obj.get("name"), str):
                    raise ValueError("invalid OpenAPI parameter")
                location = obj.get("in")
                selected[(location, obj["name"].lower() if location == "header" else obj["name"])] = obj
            for (location, _), param in selected.items():
                if "x-baize-managed-value" not in param:
                    continue
                value = param["x-baize-managed-value"]
                match = re.fullmatch(r"\$\{secret:([A-Za-z0-9_.-]+)\}", value) if isinstance(value, str) else None
                if location != "header" or not match:
                    raise ValueError("managed values require a header and complete ${secret:name}")
                managed[param["name"]] = match.group(1)
            _remove_headers(item, operation, managed, spec)
    return spec, managed


def _remove_headers(item, operation, managed, spec):
    protected = {name.lower() for name in managed}
    for container in (item, operation):
        if "parameters" not in container:
            continue
        retained = []
        for param in container["parameters"]:
            obj = param
            if "$ref" in param:
                key = param["$ref"].rsplit("/", 1)[-1].replace("~1", "/").replace("~0", "~")
                obj = spec["components"]["parameters"][key]
            if not (obj.get("in") == "header" and obj.get("name", "").lower() in protected):
                retained.append(param)
        container["parameters"] = retained
