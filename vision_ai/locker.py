"""Plate locking: turn noisy per-frame reads into one confirmed entry per vehicle."""

from __future__ import annotations

import time
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field


@dataclass
class LockConfig:
    min_reads: int = 3  # identical reads needed before a plate is locked
    window_s: float = 4.0  # reads must fall inside this time window
    min_confidence: float = 0.60  # mean OCR confidence required
    cooldown_s: float = 60.0  # same plate is not logged again for this long
    require_valid: bool = False  # only lock plates that match an Indian layout


@dataclass
class LockedPlate:
    plate: str
    confidence: float
    reads: int
    timestamp: float


@dataclass
class PlateLocker:
    config: LockConfig = field(default_factory=LockConfig)
    clock: Callable[[], float] = time.time
    _reads: dict[str, list[tuple[float, float]]] = field(default_factory=lambda: defaultdict(list))
    _last_locked: dict[str, float] = field(default_factory=dict)

    def feed(self, plate: str, confidence: float) -> LockedPlate | None:
        """Add one read. Returns a LockedPlate when the plate becomes confirmed."""
        if not plate or confidence < self.config.min_confidence * 0.5:
            return None
        now = self.clock()
        last = self._last_locked.get(plate)
        if last is not None and now - last < self.config.cooldown_s:
            return None

        reads = self._reads[plate]
        reads.append((now, confidence))
        cutoff = now - self.config.window_s
        reads[:] = [r for r in reads if r[0] >= cutoff]
        self._expire(cutoff)

        if len(reads) < self.config.min_reads:
            return None
        mean = sum(c for _, c in reads) / len(reads)
        if mean < self.config.min_confidence:
            return None

        self._last_locked[plate] = now
        locked = LockedPlate(plate=plate, confidence=mean, reads=len(reads), timestamp=now)
        del self._reads[plate]
        return locked

    def _expire(self, cutoff: float) -> None:
        for key in [k for k, v in self._reads.items() if not v or v[-1][0] < cutoff]:
            del self._reads[key]

    def reset(self) -> None:
        self._reads.clear()
        self._last_locked.clear()
