"""Allowlisted driver metadata only. Database messages can contain complete rows."""


def database_diagnostics(error: Exception) -> str:
    driver = getattr(error, "orig", None) or error
    diag = getattr(driver, "diag", None)
    fields = {
        "driver": type(driver).__name__,
        "sqlstate": getattr(driver, "sqlstate", None) or getattr(diag, "sqlstate", None),
        "schema": getattr(diag, "schema_name", None),
        "table": getattr(diag, "table_name", None),
        "column": getattr(diag, "column_name", None),
        "constraint": getattr(diag, "constraint_name", None),
    }
    return " ".join(f"{key}={ascii(value)[1:-1] if isinstance(value, str) else '-'}" for key, value in fields.items())
