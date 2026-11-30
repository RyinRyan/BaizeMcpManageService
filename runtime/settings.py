"""Deployment configuration. Values are injected by the service environment."""
import os


def required(name):
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"Missing configuration: {name}")
    return value
