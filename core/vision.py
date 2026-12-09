"""Shared result contract. No camera or model is loaded by importing this file."""

from dataclasses import dataclass
from math import isfinite


@dataclass(frozen=True)
class HandSignal:
    label: str
    confidence: float

    def __post_init__(self):
        if not isinstance(self.label, str) or not 1 <= len(self.label) <= 64:
            raise ValueError("Hand label must contain 1–64 characters")
        if (type(self.confidence) not in (int, float)
                or not 0 <= self.confidence <= 1 or not isfinite(self.confidence)):
            raise ValueError("Confidence must be a finite number between 0 and 1")


@dataclass(frozen=True)
class VisionResult:
    """One processed frame; None means a feature was not evaluated.

    Empty hand_signals means evaluated, with no recognized hands. False means
    evaluated, with no possible fall. Zero means evaluated, with no people.
    Live workers pass a monotonic frame time to StateStore.publish_vision so
    inference latency is counted in freshness. Frame receipt is not exposure.
    """

    source: str
    hand_signals: tuple[HandSignal, ...] | None = None
    possible_fall: bool | None = None
    people_count: int | None = None

    def __post_init__(self):
        if not isinstance(self.source, str) or not 1 <= len(self.source) <= 80:
            raise ValueError("Source must contain 1–80 characters")
        if self.hand_signals is not None:
            if (not isinstance(self.hand_signals, tuple) or len(self.hand_signals) > 8
                    or not all(isinstance(s, HandSignal) for s in self.hand_signals)):
                raise ValueError("Expected a tuple of at most eight HandSignals")
        if self.possible_fall is not None and type(self.possible_fall) is not bool:
            raise ValueError("possible_fall must be bool or None")
        if self.people_count is not None:
            if type(self.people_count) is not int or not 0 <= self.people_count <= 100:
                raise ValueError("people_count must be an integer from 0 to 100")
