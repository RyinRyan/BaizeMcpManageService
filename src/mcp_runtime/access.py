"""Binding check that every market tool call must pass before it is dispatched."""


def require_binding(rows, tool_name) -> tuple:
    """Check the current committed endpoint binding before dispatch."""
    matches = [row for row in rows or () if row[0] == tool_name]
    if len(matches) != 1:
        raise LookupError("Tool unavailable on this endpoint")
    return matches[0]
