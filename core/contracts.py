"""Data passed across policy/execution boundaries, with no side effects."""
from dataclasses import dataclass


@dataclass(frozen=True)
class ActionIntent:
    kind: str
    reason: str
