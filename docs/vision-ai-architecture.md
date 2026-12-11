# VISION AI architecture

## ADR-002: Phase 1 gate system (supersedes the single-camera prototype design in ADR-001)

**Status:** Accepted  **Date:** 2026-12-11

### Context

The prototype (ADR-001, kept below for history) read plates frame by frame and logged a plate once it had been
read the same way three times. That design could not tell direction, logged a vehicle twice when one
character flickered, logged nothing for a vehicle whose plate was unreadable, had no login, and let any
visitor point the server at any URL. Phase 1 needs a system that can be live-tested at the college gate:
one event per vehicle passage with evidence, IN/OUT/UNKNOWN direction, honest handling of uncertain
readings, review by staff, and a locked-down local dashboard, all running offline on the gate PC.

### Decision

Keep `fast_alpr` unchanged and build the gate system in `vision_ai` as a per-camera pipeline around
vehicle **tracks** instead of single reads.

```
Camera (USB / phone / RTSP / file)            one CameraWorker per enabled camera
   |  CameraSource thread: newest frame only, open/read timeouts, reconnect with back-off
   v
CameraPipeline.process_frame  (<= max_fps)
   motion gate -> vehicle detector (YOLOX) -> plate detector (YOLO-v9)
   -> Tracker (ByteTrack-style, plate-only tracks too)
   -> per track: plate assignment, size/sharpness checks, OCR (single / enhanced / two-row variants)
      and best evidence frames, stop OCR once settled
   -> LineJudge (line mode) or fixed direction (in/out lane)
   -> on track end: vote (fuzzy grouping + per-character weighted vote)
                    -> decide accepted / pending / rejected (reasons recorded)
                    -> merge with a recent duplicate, or save evidence + insert one event
   v
Database (SQLite WAL, migrations)  +  EvidenceStore (data/evidence/YYYY/MM/DD)
   v
FastAPI app: auth + roles + CSRF header, /api/*, /video/{camera} (MJPEG), /events (SSE), single-file dashboard
RetentionWorker (hourly): image/event retention and storage cap
```

| Module | Responsibility |
|---|---|
| `models.py` | Model registry (official URLs, pinned SHA-256, licences), explicit download, offline resolve and verify |
| `detectors.py` | ONNX vehicle detector (YOLOX decode + NMS), plate detector, `PlateReader` (OCR variants, per-character confidence trimmed to the text length), provider selection |
| `tracker.py` | Two-stage IoU tracker with constant-velocity prediction and time-based ageing |
| `voting.py` | Levenshtein grouping and weighted per-position voting over a track's reads |
| `recognition.py` | Accepted / pending / rejected decision with human-readable reasons |
| `direction.py` | Virtual-line crossing with a dead band; reversals and unclear paths become UNKNOWN |
| `engine.py` | Per-camera pipeline, workers, engine lifecycle, live event bus, offline replay |
| `plates.py` | Indian plate rules: normalisation, state codes, BH series, look-alike repair |
| `imaging.py` | Crops, sharpness, low-light enhancement, two-row split, motion gate |
| `db.py` | Schema migrations, events, reviews, settings, cameras, users, sessions, audit, analytics |
| `evidence.py` | Safe evidence storage and retention |
| `cameras.py`, `source.py` | Camera address policy and redaction; reconnecting capture thread |
| `auth.py`, `server.py` | Passwords, sessions, throttling; HTTP API and dashboard |
| `config.py` | Validated settings and camera configuration |
| `metrics.py` | Stage timings (p50/p95), CPU/RAM/GPU/disk |
| `evaluation.py` | Plate-level and event-level accuracy reports, verified-label export |
| `instance.py` | One running copy per data folder |
| `__main__.py` | Command line |

### Options considered

| Choice | Picked | Why |
|---|---|---|
| Unit of logging | Track (vehicle passage) | Gives one event per vehicle even when a plate is unreadable, enables direction and voting. |
| Vehicle detector | YOLOX nano/tiny (Apache-2.0) | Small, CPU-friendly, licence compatible with MIT; Ultralytics YOLOv5/8/11 were rejected because AGPL-3.0 would apply to the whole system. |
| Tracker | Own ByteTrack-style IoU tracker | Gate scenes are slow and sparse; no extra dependency or appearance model needed. |
| OCR aggregation | Fuzzy grouping + weighted character vote | Majority of exact strings splits one vehicle into two when one character flickers. |
| Uncertain readings | Pending queue, best guess kept separately | A wrong plate presented as a registration is worse than a missing one. |
| Direction | Line crossing with margin, decided at track end | Robust to jitter, stopping and reversing. |
| Duplicate passages | Merge same plate/camera/direction within a window | A vehicle that stops at the barrier can be lost and re-acquired by the tracker. |
| Long waits (line mode) | A vehicle in view longer than *Track: max age* keeps being tracked until it crosses; it is decided when it leaves, or 5 s after crossing if it stays in view | A vehicle held at the barrier for a check must still be logged when it finally drives through. |
| Two-row plates | When no valid number is read, also read the plate box extended downwards as two rows; two-row-shaped boxes may be 0.6× the minimum plate width | The plate detector often boxes only the top row of a motorcycle plate. |
| Auth | Local accounts, server-side sessions, CSRF header | No external identity service (Phase 1 is offline); easy to audit. |
| Storage | SQLite WAL + files on disk | Zero setup, crash-safe, easy to back up and inspect. |

### Consequences

- Each extra camera adds a full pipeline; on a 2-core PC more than one camera will be slow.
- Accuracy on Indian plates depends on an OCR model not trained on them; the evaluation tools exist so
  this can be measured on gate footage before relying on auto-accepted results.
- COCO vehicle classes cannot tell scooter, van or auto-rickshaw; reviewers can set those by hand.
- Phase 2 (not started): custom vehicle classes, OCR fine-tuning on verified gate data, optional sync to a
  central server.

---

## ADR-001: Live camera and dashboard layer (prototype, superseded)

**Status:** Superseded by ADR-002  **Date:** 2026-12-10  **Deciders:** Hari (SRM TRP ANPR team)

The prototype added a `vision_ai` package next to `fast_alpr` with: an OpenCV camera thread that keeps
only the newest frame and reconnects; an engine thread calling `ALPR.predict` up to 6 times per second
with Indian-format repair; a `PlateLocker` that logged a plate after N identical reads in a time window
with a cooldown; an SQLite entry log with snapshots; and a FastAPI server with MJPEG video, server-sent
events and a single-file dashboard without a build step. It had no login and logged plates, not vehicles.
The camera thread, MJPEG/SSE delivery, single-file dashboard, SQLite storage and Indian plate rules were
kept in Phase 1; the locker and entry store are kept only for the database upgrade path and their tests.
