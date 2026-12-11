"""C/E. Camera disconnection and reconnection against a fake Android IP Webcam (MJPEG over HTTP).

Two failure styles: 'close' = the app stops (socket closed); 'stall' = the phone drops off Wi-Fi
(socket stays open, no data arrives)."""

import json
from pathlib import Path
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from vision_ai.source import CameraSource  # noqa: E402

STATE = {"mode": "ok"}  # ok | close | stall


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        if STATE["mode"] != "ok":
            if STATE["mode"] == "stall":
                time.sleep(3600)
            return
        self.send_response(200)
        self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
        self.end_headers()
        n = 0
        try:
            while True:
                if STATE["mode"] == "close":
                    return
                if STATE["mode"] == "stall":
                    time.sleep(0.2)
                    continue
                img = np.full((240, 320, 3), 60, np.uint8)
                cv2.putText(img, str(n), (20, 120), cv2.FONT_HERSHEY_SIMPLEX, 1, (255, 255, 255), 2)
                _, buf = cv2.imencode(".jpg", img)
                self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + buf.tobytes() + b"\r\n")
                n += 1
                time.sleep(1 / 15)
        except OSError:
            return


srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
srv.daemon_threads = True
threading.Thread(target=srv.serve_forever, daemon=True).start()
src = CameraSource(f"http://127.0.0.1:{srv.server_address[1]}/video", label="fake-phone").start()
t0 = time.time()
while not src.status().connected and time.time() - t0 < 20:
    time.sleep(0.1)
results = {"first_frame_s": round(time.time() - t0, 2)}
for mode, outage in (("close", 10), ("stall", 10), ("close", 60)):
    time.sleep(3)
    _, n0, ts0 = src.latest_with_meta()
    STATE["mode"] = mode
    t_fail = time.time()
    detected = None
    while time.time() - t_fail < outage:
        if detected is None and not src.status().connected:
            detected = round(time.time() - t_fail, 2)
        time.sleep(0.1)
    STATE["mode"] = "ok"
    t_up = time.time()
    back = None
    while time.time() - t_up < 60:
        _, n, ts = src.latest_with_meta()
        if ts > t_up and src.status().connected:
            back = round(time.time() - t_up, 2)
            break
        time.sleep(0.1)
    st = src.status()
    results[f"{mode}_{outage}s"] = dict(marked_offline_after_s=detected, frames_again_after_restore_s=back,
                                       reconnects=st.reconnects, error_shown=st.error)
src.stop()
print(json.dumps(results, indent=1))
open("reconnect_result.json", "w").write(json.dumps(results, indent=1))
