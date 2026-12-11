"""Performance and health measurements: stage latencies, CPU/RAM/GPU, disk."""
# pylint: disable=import-outside-toplevel  # heavy/optional modules load only when needed

from __future__ import annotations

import shutil
import subprocess
import threading
import time
from collections import deque
from pathlib import Path


class RollingStat:
    """Last-N samples of one measurement with mean and percentiles (milliseconds or counts)."""

    def __init__(self, size: int = 200) -> None:
        self._values: deque[float] = deque(maxlen=size)
        self._lock = threading.Lock()
        self.count = 0

    def add(self, value: float) -> None:
        with self._lock:
            self._values.append(value)
            self.count += 1

    def summary(self) -> dict:
        with self._lock:
            vals = sorted(self._values)
        if not vals:
            return {"n": 0, "last": None, "mean": None, "p50": None, "p95": None}

        def pct(p: float) -> float:
            return round(vals[min(len(vals) - 1, int(p * (len(vals) - 1) + 0.5))], 1)

        return {
            "n": self.count,
            "last": round(self._values[-1], 1),
            "mean": round(sum(vals) / len(vals), 1),
            "p50": pct(0.5),
            "p95": pct(0.95),
        }


class StageTimer:
    """`with timer.stage("ocr"): ...` records how long the block took, in milliseconds."""

    def __init__(self) -> None:
        self.stats: dict[str, RollingStat] = {}

    def stat(self, name: str) -> RollingStat:
        if name not in self.stats:
            self.stats[name] = RollingStat()
        return self.stats[name]

    def stage(self, name: str):
        return _Timed(self.stat(name))

    def summary(self) -> dict:
        return {k: v.summary() for k, v in self.stats.items()}


class _Timed:
    def __init__(self, stat: RollingStat) -> None:
        self.stat = stat
        self.t0 = 0.0

    def __enter__(self) -> _Timed:
        self.t0 = time.perf_counter()
        return self

    def __exit__(self, *exc) -> None:
        self.stat.add((time.perf_counter() - self.t0) * 1000)


class SystemMonitor:
    """CPU, memory, GPU (via nvidia-smi when present) and disk; cached for a few seconds."""

    def __init__(self, data_dir: Path) -> None:
        self.data_dir = data_dir
        self._cache: dict = {}
        self._at = 0.0
        self._lock = threading.Lock()
        self._nvidia = shutil.which("nvidia-smi")
        try:
            import psutil  # noqa: PLC0415

            self._psutil = psutil
            self._proc = psutil.Process()
            psutil.cpu_percent(None)
            self._proc.cpu_percent(None)
        except ImportError:  # psutil is optional; health still works without it
            self._psutil = None
            self._proc = None

    def _gpu(self) -> list[dict] | None:
        if not self._nvidia:
            return None
        try:
            out = subprocess.run(
                [
                    self._nvidia,
                    "--query-gpu=name,utilization.gpu,memory.used,memory.total",
                    "--format=csv,noheader,nounits",
                ],
                capture_output=True,
                text=True,
                timeout=3,
                check=True,
            ).stdout
        except (OSError, subprocess.SubprocessError):
            return None
        gpus = []
        for line in out.strip().splitlines():
            name, util, used, total = (p.strip() for p in line.split(","))
            gpus.append(
                {
                    "name": name,
                    "util_percent": float(util),
                    "mem_used_mb": float(used),
                    "mem_total_mb": float(total),
                }
            )
        return gpus

    def snapshot(self) -> dict:
        with self._lock:
            if time.time() - self._at < 3 and self._cache:
                return self._cache
            disk = shutil.disk_usage(self.data_dir if self.data_dir.exists() else Path("."))
            snap: dict = {
                "disk_total_gb": round(disk.total / 1024**3, 1),
                "disk_free_gb": round(disk.free / 1024**3, 1),
                "gpu": self._gpu(),
                "cpu_percent": None,
                "process_cpu_percent": None,
                "ram_percent": None,
                "process_rss_mb": None,
            }
            if self._psutil:
                vm = self._psutil.virtual_memory()
                snap.update(
                    cpu_percent=self._psutil.cpu_percent(None),
                    cpu_count=self._psutil.cpu_count(),
                    process_cpu_percent=round(self._proc.cpu_percent(None), 1),
                    ram_percent=vm.percent,
                    ram_total_gb=round(vm.total / 1024**3, 1),
                    process_rss_mb=round(self._proc.memory_info().rss / 1024**2, 1),
                )
            self._cache, self._at = snap, time.time()
            return snap
