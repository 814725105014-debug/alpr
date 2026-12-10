"""Detection engine: camera -> ALPR -> plate locker -> entry log + live events."""

from __future__ import annotations

import logging
import queue
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

import cv2
import numpy as np

from vision_ai.locker import LockConfig, LockedPlate, PlateLocker
from vision_ai.plates import correct_indian, format_plate, is_valid_indian, mean_confidence, normalize
from vision_ai.source import CameraSource
from vision_ai.store import EntryStore

log = logging.getLogger("vision_ai.engine")


class Recognizer(Protocol):
    def predict(self, frame: np.ndarray) -> list[Any]: ...


@dataclass
class Detection:
    box: tuple[int, int, int, int]
    plate: str
    confidence: float
    valid: bool


@dataclass
class EngineStats:
    infer_ms: float = 0.0
    detect_fps: float = 0.0
    reads: int = 0
    last_read: str = ""
    started: float = field(default_factory=time.time)


class Engine:
    def __init__(
        self,
        store: EntryStore,
        recognizer: Recognizer | None = None,
        *,
        snapshot_dir: str | Path = "data/snapshots",
        lock_config: LockConfig | None = None,
        max_detect_fps: float = 6.0,
        indian_repair: bool = True,
    ) -> None:
        self.store = store
        self._recognizer = recognizer
        self.snapshot_dir = Path(snapshot_dir)
        self.snapshot_dir.mkdir(parents=True, exist_ok=True)
        self.locker = PlateLocker(lock_config or LockConfig())
        self.max_detect_fps = max_detect_fps
        self.indian_repair = indian_repair

        self.source: CameraSource | None = None
        self.stats = EngineStats()
        self._detections: list[Detection] = []
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._subscribers: list[queue.Queue] = []
        self._sub_lock = threading.Lock()

    # ---- lifecycle -------------------------------------------------------------------------
    def start(self, source: str | int) -> None:
        self.set_source(source)
        if self._thread is None or not self._thread.is_alive():
            self._stop.clear()
            self._thread = threading.Thread(target=self._loop, name="engine", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=5)
        if self.source:
            self.source.stop()

    def set_source(self, source: str | int) -> None:
        old = self.source
        self.source = CameraSource(source).start()
        self.locker.reset()
        with self._lock:
            self._detections = []
        if old:
            old.stop()
        self._publish({"type": "source", "label": self.source.label})

    # ---- live data -------------------------------------------------------------------------
    def frame_with_overlay(self) -> np.ndarray | None:
        if not self.source:
            return None
        frame = self.source.latest()
        if frame is None:
            return None
        with self._lock:
            detections = list(self._detections)
        for d in detections:
            x1, y1, x2, y2 = d.box
            colour = (107, 190, 43) if d.valid else (0, 190, 245)  # BGR: green / amber
            cv2.rectangle(frame, (x1, y1), (x2, y2), colour, 2)
            label = format_plate(d.plate)
            (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.6, 2)
            top = max(y1 - th - 10, 0)
            cv2.rectangle(frame, (x1, top), (x1 + tw + 10, top + th + 10), colour, -1)
            cv2.putText(frame, label, (x1 + 5, top + th + 3), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (20, 20, 20), 2)
        return frame

    def subscribe(self) -> queue.Queue:
        q: queue.Queue = queue.Queue(maxsize=200)
        with self._sub_lock:
            self._subscribers.append(q)
        return q

    def unsubscribe(self, q: queue.Queue) -> None:
        with self._sub_lock:
            if q in self._subscribers:
                self._subscribers.remove(q)

    def _publish(self, event: dict) -> None:
        with self._sub_lock:
            for q in self._subscribers:
                try:
                    q.put_nowait(event)
                except queue.Full:
                    pass

    # ---- recognizer ------------------------------------------------------------------------
    def _get_recognizer(self) -> Recognizer:
        if self._recognizer is None:
            from fast_alpr import ALPR  # imported lazily: first run downloads small ONNX models

            self._recognizer = ALPR()
        return self._recognizer

    # ---- main loop -------------------------------------------------------------------------
    def _loop(self) -> None:
        min_gap = 1.0 / self.max_detect_fps
        stamps: list[float] = []
        last_frame_id = -1
        while not self._stop.is_set():
            started = time.time()
            if not self.source:
                self._stop.wait(0.1)
                continue
            st = self.source.status()
            frame = self.source.latest()
            if frame is None or st.frames == last_frame_id:
                self._stop.wait(0.02)
                continue
            last_frame_id = st.frames
            try:
                self._process(frame)
            except Exception:  # keep the gate running whatever one frame does
                log.exception("frame processing failed")
            stamps = [t for t in stamps if started - t < 3.0] + [started]
            if len(stamps) > 1:
                self.stats.detect_fps = (len(stamps) - 1) / max(stamps[-1] - stamps[0], 1e-6)
            self._stop.wait(max(0.0, min_gap - (time.time() - started)))

    def _process(self, frame: np.ndarray) -> None:
        t0 = time.time()
        results = self._get_recognizer().predict(frame)
        self.stats.infer_ms = (time.time() - t0) * 1000

        detections: list[Detection] = []
        for r in results:
            if r.ocr is None or not r.ocr.text:
                continue
            text = normalize(r.ocr.text)
            if self.indian_repair:
                text = correct_indian(text)
            if len(text) < 4:
                continue
            bb = r.detection.bounding_box
            box = (int(bb.x1), int(bb.y1), int(bb.x2), int(bb.y2))
            conf = mean_confidence(r.ocr.confidence)
            detections.append(Detection(box, text, conf, is_valid_indian(text)))
        with self._lock:
            self._detections = detections

        for d in detections:
            self.stats.reads += 1
            self.stats.last_read = d.plate
            locked = self.locker.feed(d.plate, d.confidence)
            if locked and (d.valid or not self.locker.config.require_valid):
                self._on_lock(locked, frame, d)

    def _on_lock(self, locked: LockedPlate, frame: np.ndarray, d: Detection) -> None:
        image = self._save_snapshot(frame, d.box, locked)
        label = self.source.label if self.source else ""
        entry = self.store.add(
            locked.plate,
            locked.confidence,
            reads=locked.reads,
            valid=d.valid,
            camera=label,
            image=image,
            ts=locked.timestamp,
        )
        log.info("LOCKED %s (%.0f%%)", locked.plate, locked.confidence * 100)
        self._publish({"type": "lock", "entry": entry})

    def _save_snapshot(self, frame: np.ndarray, box: tuple, locked: LockedPlate) -> str | None:
        x1, y1, x2, y2 = box
        pad_x, pad_y = int((x2 - x1) * 0.25), int((y2 - y1) * 0.6)
        h, w = frame.shape[:2]
        crop = frame[max(y1 - pad_y, 0) : min(y2 + pad_y, h), max(x1 - pad_x, 0) : min(x2 + pad_x, w)]
        if crop.size == 0:
            return None
        name = f"{time.strftime('%Y%m%d-%H%M%S', time.localtime(locked.timestamp))}-{locked.plate}.jpg"
        ok = cv2.imwrite(str(self.snapshot_dir / name), crop, [cv2.IMWRITE_JPEG_QUALITY, 88])
        return name if ok else None
