"""Small result containers used by assembly helpers (kept separate to avoid import cycles)."""

from dataclasses import dataclass, field
from typing import Any

from app.domain.models import Issue


@dataclass
class FieldsResult:
    fields: dict[str, Any] = field(default_factory=dict)
    evidence: dict[str, str] = field(default_factory=dict)
    issues: list[Issue] = field(default_factory=list)
