"""C. Tracking, direction, duplicates on scripted scenes, real models, real pipeline.

Scenes are rendered frame by frame and fed to CameraPipeline.process_frame with explicit timestamps,
so dropouts (no frames) and repeated frames are modelled exactly. Line: horizontal at y = 0.55, IN =
moving down (towards the camera).
"""

import json
import random
import shutil
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from common import background, car_with_plate, paste, random_tn_plate  # noqa: E402

from vision_ai.config import CameraConfig, LineConfig, Settings  # noqa: E402
from vision_ai.db import Database  # noqa: E402
from vision_ai.detectors import load_models  # noqa: E402
from vision_ai.engine import CameraPipeline  # noqa: E402
from vision_ai.evidence import EvidenceStore  # noqa: E402

FPS = 8.0
W, H = 960, 540
OUT = Path("tracking_runs")


@dataclass
class Car:
    plate: str
    keys: list  # (t, cx, cy, scale)
    sprite: np.ndarray = field(default=None, repr=False)

    def at(self, t):
        k = self.keys
        if t < k[0][0] or t > k[-1][0]:
            return None
        for a, b in zip(k, k[1:]):
            if a[0] <= t <= b[0]:
                f = 0 if b[0] == a[0] else (t - a[0]) / (b[0] - a[0])
                return tuple(a[i] + (b[i] - a[i]) * f for i in (1, 2, 3))
        return k[-1][1:]


def down(t0, cx=480, dur=4.0):  # far (top) -> near (bottom)
    return [(t0, cx, 110, 0.45), (t0 + dur, cx, 470, 0.85)]


def up(t0, cx=480, dur=4.0):
    return [(t0, cx, 470, 0.85), (t0 + dur, cx, 110, 0.45)]


def y_scale(cy):
    return 0.45 + (cy - 110) / (470 - 110) * 0.40


def path(t0, pts):
    """pts: list of (dt, cy) relative to t0, scale follows cy."""
    return [(t0 + dt, cx, cy, y_scale(cy)) for dt, cx, cy in pts]


def render(cars, t, seed=0):
    canvas = background(W, H, seed)
    visible = [(c, c.at(t)) for c in cars]
    visible = [(c, p) for c, p in visible if p is not None]
    for c, (cx, cy, sc) in sorted(visible, key=lambda v: v[1][1]):  # nearer painted last
        paste(canvas, c.sprite, cx, cy, sc)
    return canvas


def run(name, cars, truth, duration, settings, *, dropouts=(), repeat=1, bundle=None):
    d = OUT / name
    shutil.rmtree(d, ignore_errors=True)
    d.mkdir(parents=True)
    db = Database(d / "v.db")
    ev = EvidenceStore(d / "evidence")
    cam = CameraConfig(id="gate", name="gate", source="demo", mode="line",
                       line=LineConfig(x1=0, y1=0.55, x2=1, y2=0.55, in_side="right"))
    pipe = CameraPipeline(cam, bundle, db, ev, lambda: settings, live=False)
    events = []
    n = int(duration * FPS)
    t_start = 1_800_000_000.0
    frames = 0
    wall = time.perf_counter()
    for i in range(n + 1):
        t = i / FPS
        if any(a <= t < b for a, b in dropouts):
            continue
        frame = render(cars, t, seed=i)
        for r in range(repeat):  # repeated identical frames from a stuttering camera
            events += pipe.process_frame(frame, t_start + t + r * 1e-3)
            frames += 1
    events += pipe.flush()
    wall = time.perf_counter() - wall
    got = [(e["plate_candidate"], e["direction"], e["status"], e["merged_tracks"]) for e in events]
    # match truth by plate (exact or within 2 edits) then by order
    from vision_ai.voting import levenshtein  # noqa: PLC0415

    unmatched = list(range(len(events)))
    matches = []
    for tp, tdir in truth:
        best = None
        for j in unmatched:
            cand = events[j]["plate_candidate"] or ""
            dist = levenshtein(cand, tp) if cand else 99
            if dist <= 2 and (best is None or dist < best[1]):
                best = (j, dist)
        if best is None:  # fall back: any remaining event without a plate
            for j in unmatched:
                if not events[j]["plate_candidate"]:
                    best = (j, 99)
                    break
        if best:
            unmatched.remove(best[0])
            e = events[best[0]]
            matches.append(dict(truth=tp, dir_truth=tdir, plate=e["plate_candidate"], dir=e["direction"],
                                status=e["status"], plate_exact=e["plate_candidate"] == tp,
                                trusted_plate=e["plate"], dir_ok=e["direction"] == tdir))
        else:
            matches.append(dict(truth=tp, dir_truth=tdir, missed=True))
    extra = [dict(plate=events[j]["plate_candidate"], dir=events[j]["direction"], status=events[j]["status"])
             for j in unmatched]
    res = dict(scenario=name, expected=len(truth), events=len(events), matches=matches, extra_events=extra,
               frames=frames, wall_s=round(wall, 1), counters=pipe.stats.__dict__.copy(),
               reasons=[(e["direction_reason"], e["status_reason"]) for e in events])
    db.close()
    return res


def main():
    s = Settings()
    s.detection.motion_gate = True
    bundle = load_models(s.detection, s.ocr, Path(__file__).resolve().parents[2] / "models")
    rng = random.Random(7)

    def car(keys, two_row=False):
        p = random_tn_plate(rng)
        return Car(p, keys, car_with_plate(p, two_row))

    scenarios = []
    a = car(down(1.0)); scenarios.append(("in_pass", [a], [(a.plate, "IN")], 6.5, {}))
    a = car(up(1.0)); scenarios.append(("out_pass", [a], [(a.plate, "OUT")], 6.5, {}))
    a = car(path(1.0, [(0, 480, 110), (1.5, 480, 230), (6.5, 480, 230), (8.5, 480, 470)]))
    scenarios.append(("stop_before_line_5s", [a], [(a.plate, "IN")], 10.5, {}))
    a = car(path(1.0, [(0, 480, 110), (1.8, 480, 262), (6.8, 480, 262), (8.8, 480, 470)]))
    scenarios.append(("stop_on_line_5s", [a], [(a.plate, "IN")], 10.5, {}))
    a = car(path(1.0, [(0, 480, 110), (2.2, 480, 400), (4.5, 480, 110)]))
    scenarios.append(("cross_then_reverse_out", [a], [(a.plate, "UNKNOWN")], 7.0, {}))
    a = car(path(1.0, [(0, 480, 110), (1.5, 480, 220), (3.0, 480, 110)]))
    scenarios.append(("approach_then_reverse_no_cross", [a], [], 5.0, {}))
    a, b = car(down(1.0, cx=260)), car(down(1.0, cx=700))
    scenarios.append(("two_side_by_side_in", [a, b], [(a.plate, "IN"), (b.plate, "IN")], 6.5, {}))
    a, b = car(down(1.0)), car(down(2.5))
    scenarios.append(("close_following_1.5s", [a, b], [(a.plate, "IN"), (b.plate, "IN")], 8.0, {}))
    a, b = car(down(1.0, cx=260)), car(up(1.0, cx=700))
    scenarios.append(("opposite_directions", [a, b], [(a.plate, "IN"), (b.plate, "OUT")], 6.5, {}))
    a = car(down(1.0)); scenarios.append(("repeated_frames_x3", [a], [(a.plate, "IN")], 6.5, dict(repeat=3)))
    a = car(down(1.0)); scenarios.append(("dropout_1s_mid_crossing", [a], [(a.plate, "IN")], 6.5, dict(dropouts=[(2.5, 3.5)])))
    a = car(down(1.0, dur=6)); scenarios.append(("dropout_3s_mid_crossing", [a], [(a.plate, "IN")], 8.5, dict(dropouts=[(3.0, 6.0)])))
    a = car(down(1.0, dur=1.6)); scenarios.append(("fast_vehicle_1.6s", [a], [(a.plate, "IN")], 4.0, {}))
    a = car(down(1.0), two_row=True); scenarios.append(("two_row_plate_in", [a], [(a.plate, "IN")], 6.5, {}))
    a = car(path(1.0, [(0, 480, 110), (1.5, 480, 230), (31.5, 480, 230), (33.5, 480, 470)]))
    s_age = Settings(); s_age.detection.motion_gate = True; s_age.tracking.max_track_age_s = 20
    scenarios.append(("wait_30s_with_max_age_20s", [a], [(a.plate, "IN")], 35.0, dict(settings=s_age)))

    results = []
    for name, cars, truth, dur, kw in scenarios:
        settings = kw.pop("settings", s)
        r = run(name, cars, truth, dur, settings, bundle=bundle, **kw)
        results.append(r)
        ok = r["events"] == r["expected"] and all(m.get("dir_ok") for m in r["matches"])
        print(f"{name:32} expected {r['expected']} got {r['events']}  "
              + "; ".join(f"{m.get('truth')}->{m.get('plate')} {m.get('dir')} {m.get('status')}" for m in r["matches"])
              + (f"  EXTRA {r['extra_events']}" if r["extra_events"] else "")
              + f"  [{'PASS' if ok else 'FAIL'}] {r['wall_s']}s", flush=True)
    Path("tracking_result.json").write_text(json.dumps(results, indent=2, default=str))


if __name__ == "__main__":
    main()
