# VISION AI: collecting and labelling a gate dataset

The only trustworthy accuracy numbers come from footage of **this** gate, labelled by people. This page
describes how to record it, label it, split it and use it, without leaking test data into training.

## 1. Rules

1. **Split by session, never by frame.** Adjacent frames of one vehicle are near-duplicates; if some go to
   training and some to test, the test score is inflated. A *session* is one continuous recording (one
   camera, one placement, one day part). Every vehicle passage in a session belongs to the same split.
2. **The test set is frozen.** Choose it before any model work, store it read-only, and never use it to
   train, tune thresholds or pick models. Use the validation set for tuning.
3. **Only human labels are ground truth.** OCR output, even auto-accepted, is never a training label.
   `python -m vision_ai export-verified` exports only confirmed/corrected readings by default.
4. **Privacy.** Footage shows people and vehicles. Record only the gate area, keep the data on college
   machines, restrict access, and delete raw video when the project no longer needs it.

## 2. What to record

Record with the **final camera and placement** (the same phone or CCTV, same height and angle), at the
resolution the system will use. Aim for at least 20 sessions of 30–60 minutes spread over at least 7
different days:

| Condition | Sessions (minimum) |
|---|---|
| Morning rush (7:30–9:30) | 4 |
| Midday, bright sun / harsh shadows | 3 |
| Evening rush (16:00–18:30) | 4 |
| Dusk (backlight, headlights on) | 3 |
| Night (gate lighting only) | 4 |
| Rain or wet road | 2 (when it happens) |

Make sure the sessions together contain: cars, motorcycles, scooters, autos, vans, buses, trucks;
two-row plates; dirty, bent, faded, non-standard or handwritten plates; vehicles that stop at the
barrier, reverse, or pass close together; IN and OUT in similar numbers.

How to record: in the Android IP Webcam app use *Record video* on the phone, or for RTSP run
`ffmpeg -rtsp_transport tcp -i "rtsp://..." -c copy -t 3600 session.mp4` on the gate PC. Name files
`YYYYMMDD_HHMM_<camera>_<condition>.mp4` (for example `20270110_0745_gate_morning.mp4`).

## 3. Labelling

For each session create `<session>.truth.csv`:

```
ts,plate,direction,vehicle_type,plate_visible,notes
12.4,TN45AB1234,IN,car,yes,
31.0,,OUT,motorcycle,no,plate covered by rider's leg
45.8,TN09BK4321,IN,scooter,partly,two-row plate
```

- `ts`: seconds from the start of the video when the vehicle crosses the gate line.
- `plate`: exactly as on the plate, no spaces; empty if a person cannot read it from the video.
- `direction`: IN or OUT as a person sees it.
- `vehicle_type`: car, motorcycle, scooter, bus, van, truck, auto_rickshaw, bicycle, other.
- `plate_visible`: yes / partly / no, so results can be reported for readable plates separately.

Label with two people where possible: one labels, the other checks 10 % of rows; resolve disagreements by
looking at the frames again. Keep a `sessions.csv` index with session, date, time, condition, camera,
split, labeller.

Plate-level images (optional, for OCR work): `python -m vision_ai export-verified --out <folder>` after
staff have reviewed events, or crop plates by hand into a folder with `labels.csv`
(`filename,plate[,x1,y1,x2,y2]`).

## 4. Splits

Assign whole **days** (better) or whole **sessions** to splits before looking at results:

| Split | Share | Use |
|---|---|---|
| train | about 60 % of days | fine-tuning models (Phase 2) |
| validation | about 20 % of days | thresholds, model choice, early stopping |
| test | about 20 % of days, covering every condition | final numbers only; frozen |

Record the split per session in `sessions.csv`. If a plate number appears in several splits (the same
staff car every day) that is fine for event evaluation; for OCR training, also check that test results
are reported separately for plates never seen in training.

## 5. Running the evaluation

```powershell
python -m vision_ai replay data\videos\20270110_0745_gate_morning.mp4 --mode line --line 0.05,0.6,0.95,0.6 --in-side left --settings-from data\vision_ai.db --data-dir data\eval\20270110_0745
python -m vision_ai evaluate events --truth 20270110_0745_gate_morning.truth.csv --db data\eval\20270110_0745\vision_ai.db --report data\eval\20270110_0745\report.json
```

Report per condition and in total: missed-vehicle rate, duplicate-event rate, false-event rate, direction
accuracy, exact plate accuracy and character error rate (all plates, and readable plates only), the
wrong-plate rate among auto-accepted events, the share sent to review, and the p50/p95 processing time
from `benchmark`. Keep every report with the git commit and model versions it was produced with.
