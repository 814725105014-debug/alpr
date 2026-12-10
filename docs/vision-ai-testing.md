# VISION AI test plan

Run everything: `pip install -e ".[dashboard]" pytest httpx && pytest`
Real-model smoke test (downloads about 10 MB of ONNX models): `VISION_AI_REAL_MODEL=1 pytest -k real_model`

| Area | Type | What is checked | File |
|---|---|---|---|
| Plate text rules | Unit | Normalising, Indian layouts, state codes, BH series, look-alike repair (never rewrites a valid-looking plate), formatting | `tests/test_plates.py` |
| Plate locking | Unit | Locks after N reads, no pooling across plates, low confidence, time window, cooldown, reset | `tests/test_locker.py` |
| Entry log | Unit | Insert, newest first, search, stats, hourly buckets, CSV, survives restart | `tests/test_store.py` |
| Camera input | Integration | Address shortcuts; **a fake Android "IP Webcam" MJPEG server** connects and streams fresh frames; dead camera reports an error instead of crashing; video file loops; passwords hidden in labels | `tests/test_source.py` |
| Engine | Integration | One entry per vehicle (no duplicates), snapshot saved, OCR repair, flicker does not lock, "Indian only" mode, overlay, SSE event | `tests/test_engine_and_api.py` |
| HTTP API | Integration | Every endpoint, snapshot path-traversal blocked, switching to a phone camera at runtime, setting limits clamped | `tests/test_engine_and_api.py` |
| Real models | Smoke (opt-in) | Reads the sample plate in `assets/` | `tests/test_engine_and_api.py` |

Not automated yet (do by hand before each release): a real phone over Wi-Fi, a real CCTV RTSP stream, night
and rain footage, and the dashboard in a real browser on the gate laptop.

Targets: logic modules (plates, locker, store) fully covered; every API route has at least one test.
