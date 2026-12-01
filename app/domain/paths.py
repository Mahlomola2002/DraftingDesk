"""Dotted-path helpers for nested proposal dicts.

The agents and validator refer to fields as dotted paths ("strategy.keyFigures.totalInvestment").
These small utilities read, write and flatten nested dicts using that notation so the rest of
the code never hand-rolls dict traversal.
"""

from typing import Any


def get_path(data: dict, path: str, default: Any = None) -> Any:
    cur: Any = data
    for part in path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return default
        cur = cur[part]
    return cur


def set_path(data: dict, path: str, value: Any) -> None:
    parts = path.split(".")
    cur = data
    for part in parts[:-1]:
        nxt = cur.get(part)
        if not isinstance(nxt, dict):
            nxt = {}
            cur[part] = nxt
        cur = nxt
    cur[parts[-1]] = value


def flatten(data: dict, prefix: str = "") -> dict[str, Any]:
    """Flatten a nested dict to {dotted.path: leaf_value}."""
    out: dict[str, Any] = {}
    for key, val in data.items():
        full = f"{prefix}.{key}" if prefix else key
        if isinstance(val, dict):
            out.update(flatten(val, full))
        else:
            out[full] = val
    return out
