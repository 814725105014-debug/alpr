"""Shared fixtures: a fake phone camera (IP Webcam style MJPEG server) and a fake recognizer."""

from __future__ import annotations

import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

ASSETS = Path(__file__).resolve().parent.parent / "assets"


def scene(n: int = 0) -> np.ndarray:
    img = np.full((240, 320, 3), 60, np.uint8)
    cv2.putText(img, f"frame {n}", (20, 120), cv2.FONT_HERSHEY_SIMPLEX, 1, (255, 255, 255), 2)
    return img


class _MjpegHandler(BaseHTTPRequestHandler):
    def log_message(self, *_args) -> None:  # silence test output
        pass

    def do_GET(self) -> None:  # noqa: N802
        if self.path != "/video":
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
        self.end_headers()
        n = 0
        try:
            while True:
                ok, buf = cv2.imencode(".jpg", scene(n))
                self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + buf.tobytes() + b"\r\n")
                n += 1
                time.sleep(1 / 20)
        except (BrokenPipeError, ConnectionResetError):
            return


@pytest.fixture
def phone_camera():
    """Behaves like the Android 'IP Webcam' app: serves MJPEG at http://host:port/video."""
    server = ThreadingHTTPServer(("127.0.0.1", 0), _MjpegHandler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


class FakeRecognizer:
    """Returns scripted plate reads so engine logic can be tested without ONNX models."""

    def __init__(self, reads: list[tuple[str, float]]) -> None:
        self.reads = reads
        self.calls = 0

    def predict(self, frame: np.ndarray) -> list:
        text, conf = self.reads[min(self.calls, len(self.reads) - 1)]
        self.calls += 1
        if not text:
            return []
        h, w = frame.shape[:2]
        box = SimpleNamespace(x1=w // 4, y1=h // 3, x2=w // 2, y2=h // 2)
        return [SimpleNamespace(detection=SimpleNamespace(bounding_box=box), ocr=SimpleNamespace(text=text, confidence=conf))]


@pytest.fixture
def fake_recognizer():
    return FakeRecognizer
