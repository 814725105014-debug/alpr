# VISION AI – Phase 1 implementation report

Repository: `E:\VISION AI\alpr` (clone of `814725105014-debug/alpr`, branch `main`, base commit `d98fbc6`).
All work is **uncommitted** in the working tree. Nothing has been committed, staged or pushed, the Git
identity and history are unchanged, and no bots, apps or cloud services were added. Phase 2 has not been
started.

---

## 1. Updated repository structure

```
alpr/
├── fast_alpr/                 upstream library, MIT, content unchanged
├── vision_ai/
│   ├── __main__.py            CLI: run, check, models, user, camera, replay, benchmark, evaluate, export-verified   (rewritten)
│   ├── engine.py              per-camera pipeline, workers, event bus, offline replay                                   (rewritten)
│   ├── server.py              FastAPI app: auth, roles, CSRF header, API, MJPEG, SSE                                    (rewritten)
│   ├── source.py              reconnecting capture thread (+ open/read timeouts, reconnect count, frame timestamps)     (modified)
│   ├── static/index.html      dashboard: sign-in, Live, History, Analytics, Review, Settings                           (rewritten)
│   ├── models.py              NEW model registry: official URLs, pinned SHA-256, licences, download/verify, offline resolve
│   ├── detectors.py           NEW YOLOX vehicle detector, plate detector, PlateReader (OCR variants)
│   ├── tracker.py             NEW ByteTrack-style tracker
│   ├── voting.py              NEW fuzzy grouping + weighted per-character vote
│   ├── recognition.py         NEW accepted / pending / rejected decision with reasons
│   ├── direction.py           NEW virtual-line judge (IN/OUT/UNKNOWN)
│   ├── imaging.py             NEW crops, sharpness, low-light enhancement, two-row split, motion gate
│   ├── config.py              NEW validated settings and camera configuration
│   ├── db.py                  NEW SQLite WAL database with migrations
│   ├── evidence.py            NEW evidence storage + retention worker
│   ├── cameras.py             NEW camera address policy, redaction, {env:NAME} secrets
│   ├── auth.py                NEW scrypt passwords, session tokens, login throttle
│   ├── metrics.py             NEW stage timings p50/p95, CPU/RAM/GPU/disk
│   ├── evaluation.py          NEW accuracy reports, verified-label export
│   ├── instance.py            NEW one running copy per data folder
│   ├── plates.py, locker.py, store.py   prototype modules, kept (Indian rules; upgrade path)
├── tests/
│   ├── conftest.py            fake phone camera + scripted gate scenes with fake models (rewritten)
│   ├── test_pipeline.py, test_units.py, test_db.py, test_api.py, test_real_models.py   NEW
│   ├── test_plates.py, test_locker.py, test_source.py, test_store.py                    kept (docstrings/formatting only)
│   └── test_engine_and_api.py  REMOVED (see §3)
├── test/                      upstream fast_alpr tests, unchanged
├── docs/
│   ├── vision-ai-setup.md, vision-ai-cameras.md, vision-ai-reference.md, vision-ai-models.md   NEW
│   └── vision-ai-architecture.md, vision-ai-testing.md                                          rewritten
├── models/                    downloaded ONNX models (git-ignored)
├── .github/workflows/         branch master→main; release no longer publishes to PyPI under "fast-alpr"
├── pyproject.toml, uv.lock, Makefile, .gitignore, README.md   updated
```

## 2. Implemented features

**Detection and classification.** YOLOX-nano (default) or YOLOX-tiny vehicle detector (COCO: car,
motorcycle, bus, truck, optional bicycle), YOLO-v9-t plate detector, configurable confidence and IoU
thresholds, class-agnostic NMS, CPU baseline with automatic CUDA / DirectML / OpenVINO selection, motion
gate, FPS cap.

**Tracking and OCR voting.** ByteTrack-style two-stage tracker with velocity prediction and time-based
ageing; plate-only tracks for close-ups; per-track OCR with size/sharpness checks, a read budget and early
stop once readings agree; OCR variants (normal, low-light enhanced, two-row split); per-character confidence
(padding slots removed, which fixes inflated confidence in the prototype); Levenshtein grouping and
weighted per-position voting.

**Indian / Tamil Nadu plates.** State codes, BH series, look-alike repair only in positions where a letter
or digit is required, valid-format check used in the accept decision.

**Three outcomes.** *Accepted* only when all thresholds and the format check pass; *pending* (review queue)
with listed reasons otherwise; *rejected* for very low confidence with too few reads. The trusted `plate`
field stays empty unless accepted or human-verified; the best guess is kept separately.

**Direction.** Entry-lane (IN), exit-lane (OUT) and virtual-line modes; line crossing with a dead band;
reversals and unclear paths become UNKNOWN with a reason; stopping vehicles handled by tracking plus
duplicate merging.

**One event per passage** with full evidence (frame, vehicle, plate crop), timing, confidences, candidates,
track path, model versions and merged-track count.

**Database.** SQLite WAL, numbered transactional migrations, automatic prototype upgrade, persistent settings
and cameras, users/sessions/audit, search and filters, streaming CSV export without a row cap
(formula-injection safe), plate history, analytics, safe evidence storage, retention by age and storage cap.

**Dashboard.** Sign-in; Live (multi-camera video, timings, live event cards); History (filters, evidence
viewer, plate history, CSV); Analytics (hourly, 7-day, types, outcomes, frequent plates, on-campus count
labelled approximate); Review (confirm / correct / reject, candidates, direction and type); Settings
(cameras with test and line drawing on a snapshot, thresholds, storage, users, system health, activity log).

**Security.** Accounts with security/operator/admin roles; scrypt; server-side sessions (hashed tokens,
HttpOnly SameSite=Strict cookie); CSRF header on all state changes; login throttling; camera addresses
limited to private networks / allow-listed hosts / USB / `data/videos` files; credentials redacted
everywhere and storable as `{env:NAME}`; evidence served by id only; CSP and security headers; API docs
disabled; localhost by default, `--allow-lan` required for LAN, public IPs refused; audit log.

**Reliability and diagnostics.** Per-camera capture and processing threads; 5 s open/read timeouts so a dead
camera does not block others; reconnect with back-off; single instance per data folder; models never
downloaded at run time; p50/p95 per stage, capture-to-result and track-end-to-event latency, CPU/RAM/GPU/disk,
DB and storage health.

**Evaluation.** `evaluate events` (missed, duplicate, false events, exact plate accuracy, CER, wrong-plate
rate, direction accuracy, trusted-wrong rate), `evaluate plates` (detection precision/recall, OCR accuracy,
CER, latency), `replay`, `benchmark`, `export-verified` (human-verified labels only by default).

**CI / tooling.** Workflows target `main` (they targeted `master`, so CI never ran); release builds and
attaches distributions to a GitHub release instead of publishing to PyPI as `fast-alpr`; Makefile lints and
tests `vision_ai/` and `tests/`; `uv.lock` regenerated and consistent; ruff, pylint (10.00/10), mypy clean.

## 3. Preserved features

- `fast_alpr` library and its MIT licence: content unchanged, its tests pass.
- Camera types: USB, Android IP Webcam / DroidCam, RTSP, looping video file, `demo`; address shortcuts.
- MJPEG live video, server-sent events, single-file offline dashboard, HSRP-style plate display, light/dark theme.
- Indian plate rules (`plates.py`).
- Prototype data: an existing `entries` table is migrated into `events` automatically.
- Prototype CLI: `--source` (now validated and saved as camera `main`) and `--check`; `/api/entries`
  (now requires sign-in).
- Prototype `locker.py` and `store.py` with their tests (used by the upgrade-path test).
- **Removed with justification:** `tests/test_engine_and_api.py` targeted the frame-by-frame engine and the
  unauthenticated API that Phase 1 replaces. Its camera, plate-rule and storage cases remain in the kept test
  files, and its engine/API cases were rewritten against the new design in `test_pipeline.py` and
  `test_api.py`. The old dashboard's unauthenticated camera switching was removed on purpose (security
  requirement). The fixed "SRM TRP · Main gate" header label was dropped: the dashboard now shows each
  camera's configured name.

## 4. New dependencies

| Package | Where | Why |
|---|---|---|
| `psutil>=5.9` | `dashboard` extra | CPU/RAM/process metrics on *System health* and in `benchmark` |
| `open-image-models>=0.6.0` (was ≥0.5.1) | core | 0.6 can load the plate detector from a local file (`create_detector`), needed for offline operation |
| (dev) pydantic mypy plugin config | `pyproject.toml` | Correct type checking of settings models (pydantic already comes with FastAPI) |

No other runtime packages were added. `vision_ai` needs the `dashboard` extra (FastAPI brings pydantic).
The distribution was renamed from `fast-alpr` to `vision-ai` (0.5.0) so it cannot be confused with or
published as the upstream package; the `fast_alpr` import name is unchanged.

## 5. Models and licences

| Model | Task | Licence | Source |
|---|---|---|---|
| yolox-nano (default) | vehicles | Apache-2.0 | Megvii-BaseDetection/YOLOX release 0.1.1rc0 (COCO) |
| yolox-tiny | vehicles | Apache-2.0 | same |
| yolo-v9-t-384 plate | plates | MIT | ankandrew/open-image-models |
| cct-xs-v2-global (default) | OCR | MIT | ankandrew/fast-plate-ocr |
| cct-s-v2-global | OCR | MIT | same |

All five were downloaded (39 MB) to `models/` and verified against pinned SHA-256 hashes. Ultralytics
YOLOv5/8/11 were not used because their AGPL-3.0 licence would apply to the whole system.

## 6. Test results (measured on the development PC)

- `python -m pytest` (VISION AI + upstream): **140 passed, 0 failed, 0 skipped** (real-model tests ran
  because models are installed).
- Real models on `assets/test_image.png`: plate read `5AU5341`; synthetic clip of that car crossing a line →
  exactly one IN event, status *pending* (not an Indian format, so correctly not auto-accepted).
- Dashboard checked in a browser against a running server with seeded data: sign-in, live video and HUD,
  event cards, History, Analytics, Review (a correction was saved and shown as *Corrected*), camera editor
  with snapshot, System health, Users, Activity log. No console errors except the expected 401 before sign-in.
- `ruff check` and `ruff format --check`: clean. `mypy`: no issues (40 files). `pylint`: 10.00/10.
  `yamllint`: only CRLF line-ending reports caused by the Windows checkout (`core.autocrlf=true`); Git stores
  LF, so Linux CI sees LF.
- `benchmark` (AMD PRO A4-4350B, 2 cores, 3.5 GB RAM, CPU only, yolox-nano + cct-xs, 60-frame synthetic
  518×900 clip): **2.21 processed frames/s**; vehicle detection p50 174 ms (p95 262), plate detection p50
  221 ms (p95 413), OCR p50 21 ms (p95 45), tracking 0.3 ms, frame total p50 414 ms (p95 587).
- **Not measured:** any accuracy on Indian plates or real gate footage, GPU speed, real phone/RTSP cameras,
  long-running stability.

## 7. Known limitations

- The OCR models are not trained on Indian plates; accuracy at the gate is unknown until measured.
- COCO has no scooter, van or auto-rickshaw class (reviewers can set them by hand).
- Two-row and low-light handling are implemented but unverified on real plates; no perspective correction.
- The development PC is slow (about 2 frames/s); fast vehicles may be read in only a few frames. A 4+ core
  CPU or a GPU is recommended for the gate.
- The on-campus count is approximate by design.
- HTTPS only via `--ssl-certfile/--ssl-keyfile` or a reverse proxy; no built-in certificate management.
- Several cameras on one weak PC share the CPU.
- `fast_alpr` and `test/` show CRLF format warnings on Windows only (checkout setting), not real issues.

## 8. Install commands (Windows)

```powershell
cd "E:\VISION AI\alpr"
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[onnx,dashboard]"
python -m vision_ai models download
python -m vision_ai models verify
python -m vision_ai user add admin --role admin
```

(The existing `.venv` in this folder already has everything installed and the models are downloaded.)

## 9. Exact start command

```powershell
cd "E:\VISION AI\alpr"
.\.venv\Scripts\python.exe -m vision_ai run
```

Then open http://127.0.0.1:8000. For other PCs on the trusted college LAN:
`.\.venv\Scripts\python.exe -m vision_ai run --host 0.0.0.0 --allow-lan`.

## 10. Camera connection steps (Android IP Webcam)

1. Phone and gate PC on the same Wi-Fi; phone on a charger; mobile data off.
2. IP Webcam: resolution 1280×720, quality ~70, *Prevent sleep*; tap *Start server*; note `192.168.x.y:8080`.
3. Dashboard → *Settings → Cameras → Add camera*: ID `gate`, name, address `192.168.x.y:8080`,
   **Test connection**.
4. Choose *Virtual line* (one camera, both directions) or *Entry/Exit lane*; for a line, click two points on
   the snapshot and check the IN arrow; **Save camera**.
5. Ask for a fixed IP (DHCP reservation) for the phone.
RTSP CCTV: `rtsp://user:{env:GATE_CAM_PASSWORD}@192.168.1.20:554/...` with the password in an environment
variable. Details: `docs/vision-ai-cameras.md`.

## 11. Live-test steps at the gate

1. Back up nothing yet (fresh install) or copy `data/` if upgrading.
2. Start the system, add the camera, watch *Live*: camera fps, AI fps, boxes on vehicles and plates.
3. Drive/ride a known vehicle IN then OUT several times; check *History* shows one event per passage with the
   right direction and photos. Flip the IN side if reversed.
4. Note real passages for 30–60 minutes (time, plate, direction) or record the video to `data/videos/`.
5. Review the *Review* queue; read the reasons to see what the camera position needs.
6. Score it: `python -m vision_ai evaluate events --truth truth.csv --db data\vision_ai.db` (or replay the
   recording into `data\eval`), and keep the report.
7. Check *System health* (fps, latency, CPU, RAM, reconnects) during busy periods; try unplugging the phone
   and confirm it reconnects.
8. Adjust camera placement first, thresholds last; re-run the evaluation after each change.

## 12. Inspecting SQLite records and evidence

- Database: `data\vision_ai.db` (WAL; safe to read while running). Example:
  `python -c "import sqlite3; c=sqlite3.connect('data/vision_ai.db'); [print(r) for r in c.execute(\"SELECT datetime(ts,'unixepoch','localtime'), direction, plate, plate_candidate, status, status_reason FROM events ORDER BY ts DESC LIMIT 20\")]"`
  or DB Browser for SQLite in read-only mode. Tables: `events`, `reviews`, `settings`, `cameras`, `users`,
  `sessions`, `audit_log`, `schema_migrations`.
- Evidence: `data\evidence\YYYY\MM\DD\<event id>_{frame|vehicle|plate}.jpg`; paths are in the event row; also
  viewable from the event details in the dashboard.
- More queries, backup and integrity check: `docs/vision-ai-reference.md#database`.

## 13. Phase 2 recommendations (not started; needs approval)

1. Collect and verify a gate dataset (confirmed/corrected readings via `export-verified`), then fine-tune the
   OCR model with `fast-plate-ocr` on Indian plates and measure the gain with `evaluate`.
2. Train or fine-tune a vehicle detector with scooter, van and auto-rickshaw classes (licence-compatible,
   e.g. YOLOX).
3. Plate perspective correction and better two-row handling, validated on real two-wheeler footage.
4. Visitor / allow-list workflows (staff, students, visitors) and alerts for unknown vehicles at night.
5. Packaging as a Windows service or installer, with automatic start and log files.
6. Optional central sync or multi-gate view, designed with the college's privacy policy (not cloud by default).
7. Hardware: a 4+ core CPU or a small GPU at the gate, and IR lighting for night.
