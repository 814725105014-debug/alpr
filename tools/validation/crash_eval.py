"""E. Hard-kill the engine while it is logging events, then check SQLite integrity, evidence
consistency (no orphan or missing images) and that it can start again.

Needs a clip from an earlier `live_perf.py ... default` run (live_runs/default/videos/gate.avi).
Run from this folder:  python crash_eval.py
"""

import json
import shutil
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from vision_ai.db import Database, EventQuery  # noqa: E402
from vision_ai.instance import InstanceLock  # noqa: E402

base = Path("live_runs/crash")
shutil.rmtree(base, ignore_errors=True)
(base / "videos").mkdir(parents=True)
shutil.copy("live_runs/default/videos/gate.avi", base / "videos" / "gate.avi")
db, ev = base / "vision_ai.db", base / "evidence"

p = subprocess.Popen(
    [sys.executable, "live_perf.py", "300", "yolox-nano", "cct-s-v2-global", "8", "1", "crash"],
    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
)
t0 = time.time()
while time.time() - t0 < 240:  # wait until a few events are stored, then kill mid-passage
    time.sleep(1)
    try:
        c = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        n = c.execute("SELECT COUNT(*) FROM events").fetchone()[0]
        c.close()
    except sqlite3.Error:
        n = 0
    if n >= 3:
        time.sleep(4.3)
        break
p.kill()  # no cleanup, like a power cut for the process
p.wait()

c = sqlite3.connect(db)
res = {
    "killed_after_s": round(time.time() - t0, 1),
    "integrity": c.execute("PRAGMA integrity_check").fetchone()[0],
    "events_after_kill": c.execute("SELECT COUNT(*) FROM events").fetchone()[0],
}
files = {str(f.relative_to(ev)).replace("\\", "/") for f in ev.rglob("*.jpg")}
refs, missing = set(), 0
for row in c.execute("SELECT frame_image, plate_image, vehicle_image FROM events"):
    for v in row:
        if v:
            refs.add(v)
            missing += not (ev / v).is_file()
res.update(
    evidence_files=len(files),
    orphan_files=len(files - refs),
    missing_files=missing,
    events_with_candidates=c.execute("SELECT COUNT(*) FROM events WHERE candidates != '[]'").fetchone()[0],
)
c.close()
with InstanceLock(base):
    res["restart_lock_ok"] = True
d = Database(db)
res["reopen_events"] = d.count_events(EventQuery())
d.close()
print(json.dumps(res, indent=1, default=str))
Path("crash_result.json").write_text(json.dumps(res, indent=1, default=str))
