"""Data passed across policy/execution boundaries, with no side effects."""
from dataclasses import dataclass, field


@dataclass(frozen=True)
class ActionIntent:
    """A requested outcome. ``reason`` may be a template filled from ``values``."""
    kind: str
    reason: str
    values: dict = field(default=None, hash=False, compare=False)
