import time

import pytest
from fastapi.testclient import TestClient

from vision_ai.engine import Engine
from vision_ai.locker import LockConfig
from vision_ai.server import create_app
from vision_ai.store import EntryStore


def wait_for(cond, timeout=8.0):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.05)
    return False


@pytest.fixture
def rig(tmp_path, fake_recognizer):
    made = []

    def build(reads, **lock):
        store = EntryStore()
        eng = Engine(
            store,
            fake_recognizer(reads),
            snapshot_dir=tmp_path / "snaps",
            lock_config=LockConfig(min_reads=3, cooldown_s=60, **lock),
            max_detect_fps=50,
        )
        made.append(eng)
        return eng, store

    yield build
    for e in made:
        e.stop()


def test_steady_reads_log_exactly_one_entry_with_snapshot(rig, tmp_path):
    eng, store = rig([("TN45AB1234", 0.95)])
    eng.start("demo")
    assert wait_for(lambda: store.list())
    time.sleep(0.5)  # more reads arrive; cooldown must stop duplicates
    rows = store.list()
    assert len(rows) == 1 and rows[0]["plate"] == "TN45AB1234" and rows[0]["valid"] == 1
    assert (tmp_path / "snaps" / rows[0]["image"]).is_file()


def test_ocr_lookalike_is_repaired_before_locking(rig):
    eng, store = rig([("TN45AB1Z34", 0.9)])
    eng.start("demo")
    assert wait_for(lambda: store.list())
    assert store.list()[0]["plate"] == "TN45AB1234"


def test_flickering_reads_do_not_lock(rig):
    eng, store = rig([(f"TN45AB{1000 + i}", 0.9) for i in range(60)] + [("", 0)])
    eng.start("demo")
    time.sleep(1.2)
    assert store.list() == []


def test_require_valid_skips_foreign_plates(rig):
    eng, store = rig([("5AU5341", 0.99)], require_valid=True)
    eng.start("demo")
    time.sleep(1.0)
    assert store.list() == []


def test_overlay_is_drawn_when_plate_seen(rig):
    eng, _ = rig([("TN45AB1234", 0.95)])
    eng.start("demo")
    assert wait_for(lambda: eng.stats.reads > 0)
    frame = eng.frame_with_overlay()
    assert frame is not None and frame.shape[2] == 3


def test_lock_event_is_published(rig):
    eng, _ = rig([("TN45AB1234", 0.95)])
    q = eng.subscribe()
    eng.start("demo")
    events = []
    assert wait_for(lambda: (events.extend(_drain(q)) or any(e["type"] == "lock" for e in events)))


def _drain(q):
    out = []
    while not q.empty():
        out.append(q.get_nowait())
    return out


def test_api_endpoints(rig, phone_camera):
    eng, store = rig([("TN45AB1234", 0.95)])
    eng.start("demo")
    assert wait_for(lambda: store.list())
    c = TestClient(create_app(eng, store))

    assert "VISION" in c.get("/").text
    s = c.get("/api/status").json()
    assert s["camera"]["connected"] and s["settings"]["min_reads"] == 3
    assert c.get("/api/entries").json()[0]["plate"] == "TN45AB1234"
    assert c.get("/api/entries?q=tn45").json()
    assert c.get("/api/entries?q=zzz").json() == []
    assert c.get("/api/stats").json()["total"] == 1
    assert "TN45AB1234" in c.get("/api/entries.csv").text

    img = c.get("/api/entries").json()[0]["image"]
    assert c.get(f"/snapshots/{img}").status_code == 200
    assert c.get("/snapshots/..%2Fsecret").status_code == 404
    assert c.get("/snapshots/nope.jpg").status_code == 404

    # phone camera: test, then switch to it
    t = c.post("/api/source/test", json={"source": phone_camera}).json()
    assert t["ok"]
    assert c.post("/api/source", json={"source": phone_camera}).json()["ok"]
    assert wait_for(lambda: "127.0.0.1" in c.get("/api/status").json()["camera"]["source"])

    assert c.post("/api/source", json={"source": "  "}).status_code == 400
    assert c.post("/api/settings", json={"min_reads": 99, "min_confidence": 5}).json()["ok"]
    cfg = c.get("/api/status").json()["settings"]
    assert cfg["min_reads"] == 10 and cfg["min_confidence"] == 1.0


@pytest.mark.skipif(not __import__("os").environ.get("VISION_AI_REAL_MODEL"), reason="downloads ONNX models")
def test_real_model_reads_sample_plate():
    """Smoke test with the real detector+OCR. Run with VISION_AI_REAL_MODEL=1."""
    import cv2

    from conftest import ASSETS
    from fast_alpr import ALPR

    res = ALPR().predict(cv2.imread(str(ASSETS / "test_image.png")))
    assert res and res[0].ocr.text == "5AU5341"
