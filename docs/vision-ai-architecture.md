# ADR-001: Live camera and dashboard layer (VISION AI)

**Status:** Accepted  **Date:** 2026-12-10  **Deciders:** Hari (SRM TRP ANPR team)

## Context
`fast-alpr` reads a single image (`ALPR.predict(frame)`). It has no camera input, no plate
confirmation and no log. The gate needs: phone / IP / CCTV / USB cameras, one clean entry per
vehicle, a searchable log, and a dashboard that works offline on the weakest gate laptop and later
ships as a Windows `.exe`.

## Decision
Add a `vision_ai` package next to `fast_alpr` (which stays untouched so upstream updates still apply).

```
Camera (USB / phone / RTSP / file)
   |  CameraSource thread: newest frame only, auto-reconnect
   v
Engine thread (<= 6 reads/s)  --ALPR.predict-->  Indian-format repair  -->  PlateLocker
   |                                                                          (N reads, window,
   |                                                                           confidence, cooldown)
   v                                                                                |
latest overlay frame                                                     EntryStore (SQLite) + snapshot JPEG
   |                                                                                |
FastAPI:  /video (MJPEG)   /events (SSE)   /api/*   /  (single HTML dashboard, no CDN, no build step)
```

## Options considered
| Choice | Picked | Why |
|---|---|---|
| Camera input | OpenCV `VideoCapture` | One API for USB, MJPEG-over-HTTP (IP Webcam, DroidCam), RTSP and files; already a dependency. |
| Frame policy | Drop stale frames | ALPR (about 40-100 ms/frame on CPU) is slower than a camera; old frames add lag, not accuracy. |
| Entry creation | Lock after N matching reads + cooldown | A single OCR read is noisy; cooldown stops a parked car being logged every second. |
| Live video | MJPEG `<img>` | Works in every browser with no JS player; simple to proxy. |
| Live events | Server-sent events | One-way push is enough; auto-reconnects; no WebSocket library. |
| Storage | SQLite file | Zero setup, offline, survives restarts, easy to bundle in the `.exe`. |
| Frontend | One static HTML file, system fonts | Offline-first; no Node toolchain; nothing to break at the gate. |

## Consequences
- Easier: swapping cameras at runtime (dashboard dialog), testing with a fake phone camera, packaging.
- Harder: more than one camera needs one engine per camera (the code assumes one for now).
- Known limit: the dashboard has no login. Run on `127.0.0.1` (default) or put it behind the college network.
  Do not expose it to the internet.
- Revisit: the global OCR model is not trained on Indian plates; measure accuracy on real gate footage and
  fine-tune with `fast-plate-ocr` if needed.

## Action items
1. [ ] Test with the real gate phone and record accuracy per lighting condition.
2. [ ] Add a plate allow-list (staff / students) and a visitor flag.
3. [ ] Package with PyInstaller into a Windows `.exe`.
