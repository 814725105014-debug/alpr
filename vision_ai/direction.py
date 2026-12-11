"""Entry/exit decisions.

Camera modes:
- `in`  : a camera that only watches the entry lane. Every completed passage is IN.
- `out` : the same for the exit lane.
- `line`: one camera, one virtual line. The direction is the side a vehicle ends up on.

Line logic (per track, on the bottom-centre point of the vehicle box):
- the signed distance to the line is turned into a *stable side* (+1/-1) only once the point is
  more than `margin` away from the line, so jitter on the line never counts as a crossing;
- every change of stable side is a crossing;
- when the track ends: no crossing -> no passage; it ended on the other side from where it
  started -> IN or OUT; it crossed but came back (reversed, U-turn) -> UNKNOWN for review.
Decisions are made once, when the track ends, so a crossing can never be recorded twice.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from vision_ai.config import LineConfig


@dataclass
class LineState:
    first_side: int = 0
    last_side: int = 0
    crossings: list[tuple[float, int]] = field(default_factory=list)  # (time, new side)


@dataclass
class DirectionDecision:
    direction: str  # IN | OUT | UNKNOWN
    passage: bool  # should an event be recorded at all?
    reason: str
    crossed_at: float | None = None


# A track that never crossed but was lost this close to the line while approaching it (or first
# seen this close while moving away) most likely crossed out of sight: an occlusion or a camera
# gap. Distances are shares of the image diagonal, measured beyond the dead band.
ONE_SIDED_NEAR = 0.06
ONE_SIDED_MIN_TRAVEL = 0.04
ONE_SIDED_REASON = "seen on one side of the line only"


class LineJudge:
    def __init__(self, line: LineConfig, frame_size: tuple[int, int]) -> None:
        self.line = line
        self.w, self.h = frame_size
        self._states: dict[int, LineState] = {}

    def signed_distance(self, x: float, y: float) -> float:
        """Positive on the left of (x1,y1)->(x2,y2) as drawn on screen, normalised by the image
        diagonal."""
        x1, y1 = self.line.x1 * self.w, self.line.y1 * self.h
        x2, y2 = self.line.x2 * self.w, self.line.y2 * self.h
        dx, dy = x2 - x1, y2 - y1
        length = math.hypot(dx, dy) or 1.0
        # Screen y grows downwards, so flip the sign to make "left" match what a person sees.
        cross = dx * (y - y1) - dy * (x - x1)
        return -cross / length / math.hypot(self.w, self.h)

    def update(self, track_id: int, point: tuple[float, float], ts: float) -> None:
        d = self.signed_distance(*point)
        side = 1 if d > self.line.margin else -1 if d < -self.line.margin else 0
        state = self._states.setdefault(track_id, LineState())
        if side == 0:
            return
        if state.first_side == 0:
            state.first_side = side
        elif side != state.last_side:
            state.crossings.append((ts, side))
        state.last_side = side

    def one_sided_reason(self, points: list[tuple[float, float]]) -> str | None:
        """For a track that did not cross: explain why it is still worth a review event, or None.
        `points` are the track's road-contact points, oldest first."""
        if len(points) < 2:
            return None
        first = abs(self.signed_distance(*points[0]))
        last = abs(self.signed_distance(*points[-1]))
        near = self.line.margin + ONE_SIDED_NEAR
        if last <= near and first - last >= ONE_SIDED_MIN_TRAVEL:
            return f"{ONE_SIDED_REASON}: lost close to the line while approaching it"
        if first <= near and last - first >= ONE_SIDED_MIN_TRAVEL:
            return f"{ONE_SIDED_REASON}: first seen close to the line, moving away"
        return None

    def last_crossing(self, track_id: int) -> float | None:
        """Time of the track's latest side change so far, or None (does not end the track)."""
        state = self._states.get(track_id)
        return state.crossings[-1][0] if state and state.crossings else None

    def decide(self, track_id: int, *, record_uncrossed: bool = False) -> DirectionDecision:
        state = self._states.pop(track_id, LineState())
        in_sign = 1 if self.line.in_side == "left" else -1
        if not state.crossings:
            return DirectionDecision("UNKNOWN", record_uncrossed, "did not cross the line")
        crossed_at = state.crossings[0][0]
        if state.last_side == state.first_side:
            return DirectionDecision(
                "UNKNOWN", True, f"crossed {len(state.crossings)} times and returned", crossed_at
            )
        direction = "IN" if state.last_side == in_sign else "OUT"
        reason = (
            "crossed the line"
            if len(state.crossings) == 1
            else f"crossed {len(state.crossings)} times"
        )
        return DirectionDecision(direction, True, reason, state.crossings[-1][0])

    def forget(self, track_id: int) -> None:
        self._states.pop(track_id, None)


def fixed_direction(mode: str) -> DirectionDecision:
    return DirectionDecision("IN" if mode == "in" else "OUT", True, f"{mode.upper()} lane camera")
