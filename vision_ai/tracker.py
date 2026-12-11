"""Multi-object tracker in the style of ByteTrack.

ByteTrack's key idea is kept: match confident detections first, then use the *low-confidence*
detections to keep existing tracks alive (a vehicle that is half hidden by the boom barrier
still has a weak detection). Differences from the reference implementation, chosen for a gate
camera on a CPU:

- constant-velocity motion model with exponential smoothing instead of a Kalman filter;
- time-based ageing (seconds, not frames), because processing FPS varies on a busy CPU;
- greedy IoU matching (sizes here are a few vehicles per frame, so optimal assignment buys nothing).
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

from vision_ai.imaging import Box


def iou(a: Box | tuple[float, ...], b: Box | tuple[float, ...]) -> float:
    ix1, iy1 = max(a[0], b[0]), max(a[1], b[1])
    ix2, iy2 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
    if inter <= 0:
        return 0.0
    area_a = max(0.0, a[2] - a[0]) * max(0.0, a[3] - a[1])
    area_b = max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])
    return inter / max(area_a + area_b - inter, 1e-9)


@dataclass
class TrackInput:
    box: Box
    confidence: float
    label: str
    source: str = "vehicle"  # "vehicle" detector or "plate" (plate seen without a vehicle box)


@dataclass
class Track:
    track_id: int
    box: tuple[float, float, float, float]
    first_seen: float
    last_seen: float
    hits: int = 1
    confirmed: bool = False
    velocity: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)
    history: list[tuple[float, Box]] = field(default_factory=list)
    labels: defaultdict[str, float] = field(
        default_factory=lambda: defaultdict(float)
    )  # summed confidence
    best_conf: float = 0.0
    source: str = "vehicle"

    def predicted(self, now: float) -> tuple[float, float, float, float]:
        dt = max(0.0, min(now - self.last_seen, 2.0))
        pred = tuple(b + v * dt for b, v in zip(self.box, self.velocity, strict=True))
        return pred  # type: ignore[return-value]

    @property
    def label(self) -> str:
        return max(self.labels, key=self.labels.__getitem__) if self.labels else "unknown"

    @property
    def label_confidence(self) -> float:
        total = sum(self.labels.values())
        return (max(self.labels.values()) / total) if total else 0.0

    @property
    def int_box(self) -> Box:
        return tuple(int(round(v)) for v in self.box)  # type: ignore[return-value] # noqa: RUF046

    @property
    def anchor(self) -> tuple[float, float]:
        """Bottom-centre of the box: where the vehicle touches the road."""
        return (self.box[0] + self.box[2]) / 2, self.box[3]


class Tracker:
    def __init__(
        self,
        *,
        high_thresh: float = 0.5,
        low_thresh: float = 0.2,
        match_iou: float = 0.25,
        min_hits: int = 3,
        max_lost_s: float = 1.5,
        history_len: int = 300,
    ) -> None:
        self.high_thresh = high_thresh
        self.low_thresh = low_thresh
        self.match_iou = match_iou
        self.min_hits = min_hits
        self.max_lost_s = max_lost_s
        self.history_len = history_len
        self.tracks: dict[int, Track] = {}
        self._next_id = 1

    def configure(self, **kwargs) -> None:
        for key, value in kwargs.items():
            if hasattr(self, key):
                setattr(self, key, value)

    def _match(
        self, track_ids: list[int], dets: list[TrackInput], now: float, min_iou: float
    ) -> tuple[list[tuple[int, int]], list[int], list[int]]:
        pairs = []
        for ti in track_ids:
            pred = self.tracks[ti].predicted(now)
            for di, det in enumerate(dets):
                score = iou(pred, det.box)
                if score >= min_iou:
                    pairs.append((score, ti, di))
        pairs.sort(reverse=True)
        used_t, used_d, matches = set(), set(), []
        for _, ti, di in pairs:
            if ti in used_t or di in used_d:
                continue
            used_t.add(ti)
            used_d.add(di)
            matches.append((ti, di))
        return (
            matches,
            [t for t in track_ids if t not in used_t],
            [d for d in range(len(dets)) if d not in used_d],
        )

    def _update_track(self, track: Track, det: TrackInput, now: float) -> None:
        dt = now - track.last_seen
        if dt > 1e-3:
            inst = tuple((n - o) / dt for n, o in zip(det.box, track.box, strict=True))
            track.velocity = tuple(
                0.6 * v + 0.4 * i for v, i in zip(track.velocity, inst, strict=True)
            )  # type: ignore[assignment]
        track.box = tuple(float(v) for v in det.box)  # type: ignore[assignment]
        track.last_seen = now
        track.hits += 1
        if det.source == "vehicle":
            track.labels[det.label] += det.confidence
            track.source = "vehicle"
        track.best_conf = max(track.best_conf, det.confidence)
        track.history.append((now, det.box))
        if len(track.history) > self.history_len:
            del track.history[: len(track.history) - self.history_len]
        if track.hits >= self.min_hits:
            track.confirmed = True

    def update(self, detections: list[TrackInput], now: float) -> tuple[list[Track], list[Track]]:
        """Feed one frame's detections. Returns (active tracks, tracks that just ended)."""
        high = [d for d in detections if d.confidence >= self.high_thresh]
        low = [d for d in detections if self.low_thresh <= d.confidence < self.high_thresh]

        ids = list(self.tracks)
        matches, rest, unmatched_high = self._match(ids, high, now, self.match_iou)
        for ti, di in matches:
            self._update_track(self.tracks[ti], high[di], now)
        # Second pass: keep tracks alive with weak detections (only already-confirmed tracks).
        rest_confirmed = [t for t in rest if self.tracks[t].confirmed]
        matches2, _, _ = self._match(rest_confirmed, low, now, max(self.match_iou, 0.4))
        for ti, di in matches2:
            self._update_track(self.tracks[ti], low[di], now)

        for di in unmatched_high:
            det = high[di]
            track = Track(
                track_id=self._next_id,
                box=tuple(float(v) for v in det.box),  # type: ignore[arg-type]
                first_seen=now,
                last_seen=now,
                best_conf=det.confidence,
                source=det.source,
                history=[(now, det.box)],
                confirmed=self.min_hits <= 1,
            )
            if det.source == "vehicle":
                track.labels[det.label] += det.confidence
            self.tracks[self._next_id] = track
            self._next_id += 1

        ended = [t for t in self.tracks.values() if now - t.last_seen > self.max_lost_s]
        for t in ended:
            del self.tracks[t.track_id]
        return list(self.tracks.values()), ended

    def flush(self) -> list[Track]:
        """End every track now (camera switched or shutting down)."""
        ended = list(self.tracks.values())
        self.tracks.clear()
        return ended

    def drop(self, track_id: int) -> Track | None:
        return self.tracks.pop(track_id, None)
