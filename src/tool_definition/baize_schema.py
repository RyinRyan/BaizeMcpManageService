"""Build the OpenAPI document of a Baize agent tool from its registration request."""

from copy import deepcopy


def make_spec(request) -> dict:
    path = "/" + request.path.lstrip("/")
    if path not in ("/chat-messages", "/workflows/run"):
        raise ValueError("Unsupported Dify operation")
    if not request.operationId.strip() or not request.appId.strip():
        raise ValueError("Missing operationId or appId")
    fields, required = {}, []
    for name, raw in request.properties.items():
        field = deepcopy(raw)
        flag = field.get("required")
        if isinstance(flag, (str, bool)):
            field.pop("required")
            if str(flag).lower() == "true":
                required.append(name)
        fields[name] = field
    props = {
        "inputs": {"type": "object", "properties": fields, "required": required},
        "files": {"type": "array", "items": {"type": "object"}},
    }
    mandatory = ["inputs"]
    if path == "/chat-messages":
        props.update(
            query={"type": "string"}, conversation_id={"type": "string"}, auto_generate_name={"type": "boolean"}
        )
        mandatory.append("query")
    schema = {"type": "object", "properties": props, "required": mandatory}
    return {
        "openapi": "3.0.3",
        "info": {"title": request.operationId, "version": "1"},
        "paths": {
            path: {
                "post": {
                    "operationId": request.operationId,
                    "summary": request.summary,
                    "description": request.description,
                    "requestBody": {"required": True, "content": {"application/json": {"schema": schema}}},
                    "responses": {"200": {"description": "Dify SSE"}},
                }
            }
        },
    }
