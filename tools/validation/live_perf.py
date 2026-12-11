"""D. Live performance: real Engine + CameraWorker on a looping video camera, sampled for N seconds.

Usage: live_perf.py <seconds> <vehicle_model> <ocr_model> <max_fps> <motion_gate 0|1> <label>
"""

import json
import sys
import threading
import time
from pathlib import Path

import cv2
import psutil

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from common import background, car_with_plate, paste  # noqa: E402

from vision_ai.config import CameraConfig, LineConfig  # noqa: E402
from vision_ai.db import Database  # noqa: E402
from vision_ai.engine import Engine  # noqa: E402
from vision_ai.evidence import EvidenceStore  # noqa: E402

secs, vmodel, omodel, max_fps, gate, label = sys.argv[1:7]
secs, max_fps, gate = float(secs), float(max_fps), gate == "1"
base = Path("live_runs") / label
videos = base / "videos"
videos.mkdir(parents=True, exist_ok=True)
clip = videos / "gate.avi"
if not clip.exists():  # 1280x720 @ 15 fps: one car every 8 s, 3 s empty road between cars
    fps, w, h = 15, 1280, 720
    vw = cv2.VideoWriter(str(clip), cv2.VideoWriter.fourcc(*"MJPG"), fps, (w, h))
    plates = ["TN45AB1234", "TN09BK4321", "TN37C7788", "TN72AZ0101"]
    for k, p in enumerate(plates):
        car = car_with_plate(p)
        for i in range(int(8 * fps)):
            t = i / fps
            fr = background(w, h, seed=i)
            if t < 5:
                f = t / 5
                paste(fr, car, w / 2, 150 + f * 480, 0.6 + 0.55 * f)
            vw.write(fr)
    vw.release()

db = Database(base / "vision_ai.db")
s = db.load_settings()
s.detection.vehicle_model = vmodel
s.ocr.ocr_model = omodel
s.processing.max_fps = max_fps
s.detection.motion_gate = gate
db.save_settings(s)
db.save_camera(CameraConfig(id="gate", name="gate", source=str(clip.resolve()), mode="line",
                            line=LineConfig(x1=0, y1=0.55, x2=1, y2=0.55, in_side="right")))
engine = Engine(db, EvidenceStore(base / "evidence"), model_dir=Path(__file__).resolve().parents[2] / "models")
# the camera address is resolved relative to the data folder's videos/
import vision_ai.cameras as cams  # noqa: E402

proc = psutil.Process()
proc.cpu_percent(None)
psutil.cpu_percent(None)
t_start = time.time()
engine.start()
while engine.bundle is None and time.time() - t_start < 120:
    time.sleep(0.2)
load_s = time.time() - t_start
samples = []
end = time.time() + secs
while time.time() < end:
    time.sleep(2.0)
    samples.append(dict(cpu_total=psutil.cpu_percent(None), cpu_proc=proc.cpu_percent(None),
                        rss_mb=proc.memory_info().rss / 2**20, ram_pct=psutil.virtual_memory().percent))
st = engine.status()
engine.stop()
cam = st["cameras"][0] if st["cameras"] else {}
events = db.list_events(__import__("vision_ai.db", fromlist=["EventQuery"]).EventQuery(limit=1000))


def avg(k):
    v = [x[k] for x in samples[2:]] or [x[k] for x in samples]
    return round(sum(v) / len(v), 1)


out = dict(label=label, vehicle_model=vmodel, ocr_model=omodel, max_fps=max_fps, motion_gate=gate,
           seconds=secs, model_load_s=round(load_s, 1), camera=cam.get("address"),
           camera_fps=cam.get("camera_fps"), processing_fps=cam.get("processing_fps"),
           capture_to_result_ms=cam.get("capture_to_result_ms"),
           stages_ms=(cam.get("pipeline") or {}).get("stages_ms"),
           event_latency_ms=(cam.get("pipeline") or {}).get("event_latency_ms"),
           counters=(cam.get("pipeline") or {}).get("counters"), error=cam.get("error"),
           cpu_total_pct=avg("cpu_total"), cpu_process_pct_of_one_core=avg("cpu_proc"),
           rss_mb_avg=avg("rss_mb"), rss_mb_max=round(max(x["rss_mb"] for x in samples), 1),
           ram_used_pct=avg("ram_pct"), cpu_cores=psutil.cpu_count(),
           events=[(e["plate_candidate"], e["direction"], e["status"]) for e in events])
print(json.dumps(out, indent=1, default=str))
Path(f"live_{label}.json").write_text(json.dumps(out, indent=1, default=str))
