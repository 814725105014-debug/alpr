# VISION AI – Phase 1.5 validation and performance audit

Date: 2026-12-11 · Code: branch `phase-1.5-validation` (based on `d98fbc6`) ·
Hardware: AMD PRO A4-4350B (2 cores), 3.5 GB RAM, no GPU, Windows 10, Python 3.12, ONNX Runtime CPU.

## 0. Read this first: what could and could not be measured

**No real gate footage, and no photo of an Indian or Tamil Nadu plate, exists on this PC or in the
repository.** The only vehicle image is `assets/test_image.png` (a non-Indian car). Therefore:

- **Real-world plate accuracy, vehicle-class accuracy, direction accuracy and duplicate/missed rates at the
  gate are NOT measured.** No number in this report is a field accuracy.
- What *was* measured, with the real models and the real pipeline code:
  - **Synthetic plate tests:** Tamil Nadu plates rendered with a generic font (OpenCV Hershey, not the HSRP
    font) onto the sample car, under controlled distance, blur, angle, light and compression. These show
    relative strengths and weaknesses and expose bugs. Absolute values will differ on real plates.
  - **Scripted scenes:** the sample car with rendered plates, driven through 17 tracking and direction
    scenarios.
  - **Live pipeline performance:** the real `Engine` and camera worker on a looping 1280×720 video camera.
  - **Camera disconnect and reconnect** against a fake Android IP Webcam stream.
  - **Hard-kill crash recovery** during active logging.
- Section 7 gives the procedure for collecting the real dataset. Real numbers need roughly a week of
  recorded and labelled gate footage (also in the repo: `docs/vision-ai-dataset.md`).

The scripts that produced these numbers are in `tools/validation/` (see its README).

**Update (same day): fixes #1, #2, #3 and #6 have been applied.** Results after the fixes are in
section 11. Sections 1–10 describe the state *before* the fixes.

---

## 1. Validation report (summary)

| Area | Result | Basis |
|---|---|---|
| Admin login | **Bug found and fixed.** `user add` crashed on passwords under 10 characters and created no account; hidden-password input hung when not run in a real console; the first account defaulted to `security`. The real `data/vision_ai.db` had **0 accounts**, so sign-in could never succeed. | Reproduced, fixed, regression test added |
| Implementation vs Phase 1 report | Features exist as described. Three behaviours fail in realistic conditions (long waits, two-row plates, default OCR model); see section 5. | Code audit + tests below |
| Plate recognition (synthetic TN) | Default OCR model `cct-xs` is weak on single-row TN plates (13–43 % exact on clean plates); `cct-s` reaches 97–100 %. Both fail on blur, plates under 45 px wide, and **all two-row plates**. | 17 conditions × 30 plates |
| Vehicle detection and tracking | 15 of 17 scenarios correct (IN, OUT, stop, reverse, side by side, close following, opposite directions, repeated frames, dropouts, fast vehicle). Failures: vehicle waiting longer than the maximum track age is **never logged**; two-row plate gives a partial plate (left *pending*, so safe). | Real models, scripted scenes |
| Direction (scripted) | 16 of 16 logged passages had the correct direction (including UNKNOWN for a reversal). | Same |
| Duplicates (scripted + live) | 0 duplicate events in 17 scenarios and 16 live passages; repeated frames ×3 produced 1 event. | Same |
| Camera reconnect | Offline detected in 1.5–6.4 s; frames resume 2.8–9.8 s after the camera returns. | Fake MJPEG camera |
| Crash recovery | Hard kill during logging: integrity `ok`, 3/3 events intact with all 3 images and OCR candidates, 0 orphan or missing files, clean restart. The vehicle in view at the moment of the kill is lost. | Measured |
| Performance | One camera works, but the CPU is saturated (about 92 % total); about 1.5–2 processed frames/s while a vehicle is in view; event appears about 1.8 s after the vehicle leaves. | Live engine, 2 × 120 s |

---

## 2. Test case matrix

Status: **M** = measured here · **M-syn** = measured on synthetic data with real models · **U** = covered by
automated unit or integration tests (fake models) · **NM** = not measured (needs real footage or hardware).

### A. Number plates

| Case | Status | Result |
|---|---|---|
| Tamil Nadu single-row plates, cars | M-syn | §3.1 |
| Motorcycles (two-row plates) | M-syn | 0 % exact (bug, §5 #2) |
| Blurry plates | M-syn | 0 % exact at σ = 1.5 and 9 px motion blur |
| Angled plates (25°, 45° yaw) | M-syn | cct-s: 100 % at 25°, 63 % at 45° |
| Low light | M-syn | cct-s: 93 % at 35 % brightness, 17 % at 15 % + noise |
| Distance (plate 120 / 88 / 60 / 45 / 35 px wide) | M-syn | cct-s: 100 / 97 / 100 / 10 / 0 % |
| Glare / over-exposure | M-syn | cct-s 100 %, cct-xs 80 % |
| Strong JPEG compression (q30) | M-syn | cct-s 77 %, cct-xs 7 % |
| Real TN plates, real fonts, dirt, non-standard plates | **NM** | needs footage |
| Indian look-alike repair | U | `tests/test_plates.py` |

### B. Vehicle detection

| Class | In the model (COCO) | Status |
|---|---|---|
| Car | yes | NM on real vehicles. Observation: the sample hatchback is labelled **truck** (0.89) on the still image. |
| Motorcycle | yes | NM |
| Scooter | **no**: appears as motorcycle | manual only (reviewer) |
| Bus | yes | NM |
| Van | **no**: appears as car or truck | manual only |
| Truck | yes | NM |
| Auto-rickshaw | **no**: appears as whatever it resembles | manual only |
| Bicycle | yes (optional) | NM |

### C. Tracking and direction (real models, scripted scenes, line mode)

| Scenario | Expected | Got | Pass |
|---|---|---|---|
| IN passage | 1 IN | 1 IN, accepted, plate exact | ✔ |
| OUT passage | 1 OUT | 1 OUT, accepted, exact | ✔ |
| Stop 5 s before line, then cross | 1 IN | 1 IN, exact | ✔ |
| Stop 5 s on the line | 1 IN | 1 IN, exact | ✔ |
| Cross, then reverse back out | 1 UNKNOWN | 1 UNKNOWN ("crossed 2 times and returned") | ✔ |
| Approach, reverse without crossing | 0 | 0 | ✔ |
| Two vehicles side by side | 2 IN | 2 IN, both exact | ✔ |
| Close following (1.5 s gap) | 2 IN | 2 IN, both exact | ✔ |
| Opposite directions at once | IN + OUT | IN + OUT, both exact | ✔ |
| Repeated camera frames (each ×3) | 1 IN | 1 IN | ✔ |
| Camera dropout 1 s mid-crossing | 1 IN | 1 IN | ✔ |
| Dropout 3 s mid-crossing | 1 IN | 1 IN | ✔ |
| Dropout 2 s with large movement | 1 IN | 1 IN | ✔ |
| Fast vehicle (1.6 s in view) | 1 IN | 1 IN, exact | ✔ |
| Two-row plate | 1 IN + plate | 1 IN, plate "TN37" (partial), pending | ✘ plate |
| Wait longer than max track age (20 s for the test; default 120 s) | 1 IN | **0 events** | ✘ (§5 #1) |
| Dropout covering the whole crossing (vehicle never seen past the line) | ideally 1 UNKNOWN | 0 events | ✘ by design (§5 #5) |
| Camera app closed (socket closed) | reconnect | offline after 1.5 s, frames again after 6.8 s | ✔ |
| Phone off Wi-Fi (stalled stream) | reconnect | offline after 6.4 s, frames again after 2.8 s | ✔ |
| Camera away for 60 s | reconnect | offline after 2.9 s, frames again after 9.8 s | ✔ |
| Real gate traffic, real direction accuracy | — | **NM** | — |

Scripted totals: 17 expected passages; 16 logged with the correct direction (94 %); 0 duplicates; 1 missed (the
long-wait bug), plus 1 "unobservable" miss.

### D. Performance

| Metric | Status | Result |
|---|---|---|
| Real camera FPS | NM (no camera here) | file camera: 8.4–9.8 fps delivered from a 15 fps source, because the CPU is saturated |
| AI processing FPS, detection and OCR latency, CPU, RAM, event latency | M | §4 |
| GPU | NM | none present |

### E. Data quality

| Check | Status | Result |
|---|---|---|
| Full-frame, vehicle and plate evidence | M | all 3 saved per event, from the same frame; correct crops |
| OCR candidate history | M | stored per event (e.g. `TN09BK4321` 5 reads 0.90 weight; `INO9BK4321` 1 read) |
| Human corrections keep the raw OCR and history | U | `tests/test_api.py` |
| SQLite integrity after hard kill | M | `ok`, no lost committed events |
| Evidence consistency after hard kill | M | 0 orphan, 0 missing |
| Retention by age and storage cap | U | `tests/test_db.py` (not run over days) |
| Offline operation | M | models load from disk; no network calls |

---

## 3. Measured accuracy results (synthetic; not field accuracy)

### 3.1 Plate recognition: one reading per image, 30 random TN plates per condition

Plate detection found the plate in 100 % of images in every condition. "Hi-conf wrong" counts wrong readings
that had a valid Indian format **and** confidence ≥ 0.8: the dangerous ones.

| Condition | cct-xs exact | cct-xs CER | cct-s exact | cct-s CER | Hi-conf wrong (xs / s) |
|---|---|---|---|---|---|
| Clean, plate 120 px wide | 13 % | 0.09 | **100 %** | 0.00 | 0 / 0 |
| Clean, 88 px | 43 % | 0.10 | **97 %** | 0.00 | 1 / 0 |
| 60 px | 3 % | 0.11 | **100 %** | 0.00 | 1 / 0 |
| 45 px | 10 % | 0.31 | 10 % | 0.39 | **10 / 4** |
| 35 px | 0 % | 0.68 | 0 % | 0.69 | 0 / 0 |
| Gaussian blur σ 1.5 | 0 % | 1.31 | 0 % | 0.80 | 0 / 0 |
| Gaussian blur σ 3 | 0 % | 1.66 | 0 % | 2.25 | 0 / 0 |
| Motion blur 9 px | 0 % | 1.46 | 0 % | 1.26 | 0 / 0 |
| Yaw 25° | 23 % | 0.09 | **100 %** | 0.00 | 3 / 0 |
| Yaw 45° | 0 % | 0.20 | 63 % | 0.05 | 3 / 3 |
| Low light (35 %) | 17 % | 0.16 | **93 %** | 0.01 | 4 / 1 |
| Night (15 % + noise) | 20 % | 0.15 | 17 % | 0.26 | 7 / 3 |
| Glare (+80) | 80 % | 0.02 | **100 %** | 0.00 | 1 / 0 |
| JPEG quality 30 | 7 % | 0.11 | 77 % | 0.07 | 0 / 1 |
| Two-row, clean | 0 % | 1.66 | 0 % | 2.23 | 0 / 0 |
| Two-row, low light | 0 % | 1.60 | 0 % | 1.00 | 0 / 0 |
| Two-row, 45 px | 0 % | 0.76 | 0 % | 0.73 | 2 / 2 |

(CER can exceed 1 when the reading is longer than the truth or nearly empty.)

Main error patterns:
- **cct-xs** drops or replaces the leading **T** ("ZN65L8386", "N65L8386", "SN77H9119"). The Indian repair
  cannot fix that, because "Z/S/N" in that position is not a look-alike substitution it is allowed to make.
- **Two-row:** the plate detector draws its box around the **top row only**, so the OCR never sees the
  number line (§5 #2).

**In motion it is better than single images suggest:** in the scripted and live scenes, voting over 5–12
readings per vehicle gave the correct plate for all single-row vehicles, even with cct-xs. That only holds
while the plate is large and sharp in several frames.

### 3.2 Vehicle classification

Not measurable without real data. The one available still image shows a hatchback classified as *truck*
(0.89). Treat vehicle type as a hint until it's measured.

---

## 4. Performance benchmark (this PC)

Live engine, one camera, 1280×720 at 15 fps (video file), 4 vehicles in a loop, motion gate on, max 8 fps,
yolox-nano, 120 s per run:

| Metric | OCR cct-xs (current default) | OCR cct-s |
|---|---|---|
| Model load | 2.7 s | 4.6 s |
| Camera frames delivered | 8.4 fps (source 15 fps) | 9.8 fps |
| Processed frames/s (average, includes cheap "nothing moved" frames) | 2.83 | 5.38 |
| Frame total p50 / p95 | 120 / 445 ms | 119 / 680 ms |
| Vehicle detection p50 / p95 | 124 / 270 ms | 122 / 256 ms |
| Plate detection p50 / p95 | 241 / 446 ms | 237 / 387 ms |
| OCR per read p50 / p95 | 39 / 94 ms | 221 / 288 ms |
| Tracking p50 | 0.1 ms | 0.1 ms |
| Capture → result p50 / p95 | 159 / 527 ms | 156 / 722 ms |
| Vehicle leaves → event stored p50 / p95 | 1748 / 1966 ms | 1803 / 1960 ms |
| CPU (whole PC, 2 cores) | 92 % | 92 % |
| Process memory | 177 MB avg, 182 max | 183 MB avg, 189 max |
| System RAM in use | 83 % of 3.5 GB | 80 % |
| Passages correct / duplicates | 8 / 0 | 8 / 0 |

Earlier offline benchmark (synthetic 518×900 clip, every frame processed): 2.21 frames/s; vehicle detection
p50 174 ms, plate detection p50 221 ms, OCR p50 21 ms.

**Is this PC suitable?**
- **One camera, slow gate traffic:** works. While a vehicle is in view, a frame takes about 0.35–0.7 s, so a
  vehicle visible for 2 s is seen in about 3–5 frames. The scripted 1.6 s vehicle was still read correctly.
- **Limits:** the CPU is at 92 % with one camera, so there is no headroom. Camera decoding already drops
  frames (8.4–9.8 of 15 fps). A second camera or yolox-tiny would overload it.
- **Note:** the processing-rate figure is an average that includes frames skipped by the motion gate.

---

## 5. Critical bugs and defects (prioritised)

| # | Severity | Defect | Evidence | Proposed fix |
|---|---|---|---|---|
| 1 | **Critical** | In line mode, a vehicle in view longer than `max_track_age_s` (default 120 s, e.g. waiting at the barrier for a check) is closed as "did not cross", **never logged**, and its later crossing is ignored. | Scenario "wait_30s_with_max_age_20s": 0 events. | When the age limit is reached and the track has not crossed: do not finalize. Keep tracking (or restart the age timer), stop further OCR, and decide only when it crosses or leaves. Add a test. |
| 2 | **High** | Two-row (motorcycle) plates: the detector boxes only the top row, so the two-row OCR path never receives a two-row crop; 0 % exact. | §3.1; debug crop shows only "TN 65". | Add an "expanded" variant: when the detected box is wide (w/h > 2), also crop the box extended downward by about 1.1× its height and read it as two rows; keep whichever reading is valid and most confident. Add a test with a rendered two-row plate. |
| 3 | **High** | Default OCR model `cct-xs` is much weaker on TN plates than `cct-s` (13–43 % vs 97–100 % on clean single readings), mostly by losing the leading "T". | §3.1 | Make `cct-s` the default. Live cost measured as acceptable (OCR runs only a few times per vehicle). Confirm on real footage. |
| 4 | **High (fixed)** | Admin login impossible: `user add` crashed on short passwords, hung without a console, and the default role was `security`. | Real DB had 0 users; reproduced. | **Done:** re-prompts with a clear message, works with piped input, first account is admin, prints where it was created. Test added. |
| 5 | Medium | A vehicle seen on only one side of the line (camera dropout covering the crossing, or the track ending near the line) is dropped silently. | Scenario "dropout_2.5s_spanning_line": 0 events. | Log such tracks as UNKNOWN, with the reason, when they ended close to the line or during a camera gap, so staff can see them in Review. |
| 6 | Medium | Plates 40–45 px wide are read, and often wrong **with high confidence** (10 of 30 at 45 px). | §3.1 | Raise `min_plate_width_px` from 40 to about 60. Keep `min_reads ≥ 2` and agreement checks; never lower them. |
| 7 | Medium | Any blur destroys OCR (0 % at σ 1.5). The sharpness threshold only down-weights blurry readings. | §3.1 | Mostly a camera problem (shutter, light, speed breaker). Also log the share of blurry reads in System health so it's visible. |
| 8 | Low | Vehicle type unreliable (hatchback → truck). | One image | Show the type as "detected type" and let reviewers fix it. Measure on real data; custom model in Phase 2. |
| 9 | Low | Evidence images come from the first good reading; OCR stops early, so the photo is often not the closest view. | Live evidence | Keep updating the evidence frame (without OCR) while the plate grows, up to a size limit. |
| 10 | Low | Evidence files are written before the event row; a crash between the two leaves orphan JPEGs that retention never removes. | Code audit (0 seen in the crash test) | Insert the row first, then the files, or sweep files with no row during retention. |
| 11 | Low | Storage-cap retention handles at most 500 events per hourly run. | Code audit | Loop until under the limit. |
| 12 | Low | `load_models()` fails if given a string instead of a `Path`. | Found while testing | Accept both. |

Nothing in sections 3–4 shows a duplicate-event problem or data corruption.

---

## 6. Recommended camera placement (from the measurements)

1. **Plate size:** at least **60 px**, ideally 80–120 px wide in the frame at the point where vehicles are
   read. Below 45 px, readings are wrong, often with high confidence. With 1280×720 and a 52 cm plate, that
   means the camera's field of view across the plate's distance should be about 5–8 m wide.
2. **Angle:** keep the horizontal angle to the plate **≤ 25°** (100 % at 25°, 63 % at 45° in the synthetic
   test). Mount along the lane, not at its side.
3. **Blur is the biggest enemy:** fixed focus on the reading zone, fast shutter (phone: disable auto
   low-light slow shutter if possible), a speed breaker just before the line, and white light at night
   (night at 15 % brightness dropped cct-s to 17 %).
4. **Height:** 1.5–3 m, slightly looking down; avoid facing headlights or the low sun.
5. **Line:** place it where every vehicle is fully visible on both sides, at least one vehicle length from
   the frame edges. A vehicle must be seen on both sides to get a direction.
6. **Two-wheelers:** they need a camera position where their rear two-row plate is large (two-row plates
   are physically smaller); after fix #2, re-test.
7. **Stream:** 1280×720 at 10–15 fps; avoid heavy compression (JPEG q30 cost cct-s 23 points).

## 7. Real gate dataset procedure

Full procedure: `docs/vision-ai-dataset.md` (new file in the repository). In short:
- Record at least 20 sessions of 30–60 min over at least 7 days with the final camera: morning rush,
  midday, evening rush, dusk, night, rain.
- Label each passage (`ts, plate, direction, vehicle_type, plate_visible`), with a second person checking 10 %.
- Split by **day**, never by frame: about 60 % train, 20 % validation, 20 % test. Freeze the test set and
  never train or tune on it.
- Train only on human-confirmed or corrected labels (`export-verified`; auto-accepted readings are excluded).
- Score with `replay` + `evaluate events`, per condition, and keep each report with the commit and model versions.

## 8. Model improvement recommendations

1. Switch the default OCR to `cct-s-v2-global` now (fix #3), then measure on real footage.
2. Fix the two-row crop (fix #2) before evaluating motorcycles at all.
3. After real data exists: fine-tune the OCR on verified **training-split** TN crops with `fast-plate-ocr`.
   Report before/after on the frozen **test** split only.
4. Vehicle classes: collect labelled crops (scooter, van, auto-rickshaw) from the training split; fine-tune a
   licence-compatible detector (YOLOX, Apache-2.0) in Phase 2.
5. Consider plate rectification (perspective correction) only if real data shows many plates beyond 25°.

## 9. Hardware recommendations (only where the measurements support them)

- **Supported by measurement:** with one camera this PC runs at about 92 % CPU, drops camera frames (8.4–9.8 of
  15 fps) and has 80–83 % of its 3.5 GB RAM in use. It has **no headroom** for a second camera, the larger
  vehicle model, or other software on the same PC. For the pilot with one camera and slow traffic it's usable.
- If a second camera (separate IN and OUT lanes) or yolox-tiny is wanted, a CPU with **4 or more cores and
  8 GB RAM** is the minimum implied by these numbers. Model time scales with cores, and capture currently
  competes with inference.
- **A GPU is not justified yet:** detection is 120–240 ms on this CPU, and a 4-core CPU should be measured
  first with `python -m vision_ai benchmark`.

## 10. Prioritised fix list

1. **#1** Long-wait vehicles never logged (critical).
2. **#2** Two-row plate crop (high).
3. **#3** Default OCR model → `cct-s` (high; one-line settings default plus a docs change).
4. **#6** Raise the minimum plate width to 60 px (medium; settings default).
5. **#5** Log one-sided tracks as UNKNOWN for review (medium).
6. Record the real dataset (section 7) and run the first real evaluation. Nothing about field accuracy can
   be claimed before this.
7. **#9, #10, #11, #12** (low).
8. **#7, #8** visibility improvements (low).

Already done in this pass: **#4** (admin account creation), the dataset procedure document, and a
regression test (141 tests pass; ruff, mypy, pylint clean).

---

## 11. Fixes applied and re-measured

| # | Fix | Change | Regression tests |
|---|---|---|---|
| 1 | Long waits | Line mode: a vehicle older than *max track age* keeps being tracked until it crosses. After crossing it is decided when it leaves, or 5 s later if it stays in view (`POST_CROSSING_GRACE_S`), so the plate can still be read as it comes closer. | `test_vehicle_waiting_longer_than_max_age_is_logged_when_it_crosses`, `test_waiting_vehicle_plate_is_read_after_it_crosses`, `test_vehicle_standing_after_crossing_is_decided_at_max_age` (the first two fail on the old code) |
| 2 | Two-row plates | When no valid number is read, the reader also reads the plate box extended 1.4× its height downwards (30 % side padding) as two rows (`two_row_ext`; setting *Look below the plate for a second row*). Two-row-shaped boxes (width/height ≤ 2.8) may be 0.6× the minimum width (same character size). Readings shorter than 6 characters (e.g. only the top row) no longer outvote full readings. | `test_two_row_plate_is_read_from_extended_crop_when_box_holds_only_top_row`, `test_extended_crop_is_not_read_when_the_plate_is_already_valid`, `test_partial_top_row_reads_do_not_outvote_the_full_plate` |
| 3 | Default OCR | `cct-s-v2-global` is now the default. | `test_ocr_defaults_follow_validation` |
| 6 | Small plates | `min_plate_width_px` default 40 → 60. | same |

Existing installations keep any settings they already saved; only unsaved settings take the new defaults.
Full suite: 149 tests pass; ruff, mypy and pylint clean.

**Re-measured (synthetic, same method as sections 2–3):**

- Scripted scenes: **15 of 15 pass**, all with the exact plate and correct direction. The two-row scene is
  now *accepted* as TN37LR9978 (was pending "TN37"). The 30 s wait with max age 20 s is now logged IN and
  accepted (was missed).
- Plate level, default reader (cct-s), 30 plates each:

| Condition | Exact before (cct-s) | Exact after | CER after | Hi-conf wrong after |
|---|---|---|---|---|
| Two-row, clean | 0 % | **100 %** | 0.00 | 0 |
| Two-row, low light | 0 % | **93 %** | 0.01 | 1 |
| Two-row, 45 px | 0 % | 63 % | 0.06 | 9 |
| Single-row clean 88 px | 97 % | 100 % | 0.00 | 0 |
| Single-row 60 px | 100 % | 100 % | 0.00 | 0 |
| Angle 25° | 100 % | 100 % | 0.00 | 0 |

The "after" runs crop the plate the way the engine does (slightly padded), so part of the single-row
change may come from that, not from the fixes. Single-row results did not get worse (the extended read
only runs when no valid number was found). Small two-row plates (45 px) still produce confident wrong
readings: keep `min_reads ≥ 2` and the agreement checks, and place the camera so two-wheeler plates are
large (section 6).

Caveats: the 1.4× / 30 % / 0.6× proportions were tuned on rendered plates and must be checked on real
footage; with the 0.6× rule a strongly angled single-row plate (box width/height ≤ 2.8) is also read from
36 px wide.

**Still open** (from section 10): #5 one-sided tracks logged as UNKNOWN, #7–#12, and recording the real
dataset. Live performance was not re-measured after the fixes; the section 4 cct-s run (92 % CPU, about
1.8 s event latency) is the reference.
