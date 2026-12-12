"""VISION AI desktop launcher: the program behind the Start-menu and desktop shortcuts.

It starts the gate system on this PC only (127.0.0.1), opens the dashboard in the default browser
and shows a small control window with "Open dashboard" and "Stop VISION AI". Closing the control
window stops the system cleanly (cameras released, database closed).

If VISION AI is already running, the launcher only opens the dashboard, so a guard who
double-clicks the shortcut twice never starts a second copy.

    python -m vision_ai.desktop                 # default folders (see below)
    python -m vision_ai.desktop --no-window     # same, without the control window

Default folders: on Windows the data (database, evidence photos, logs) lives in
%LOCALAPPDATA%\\VISION AI\\data; elsewhere in ~/.local/share/vision-ai. The AI models are read from
the "models" folder next to the installed program.
"""

from __future__ import annotations

# Heavy parts (engine, server, Tk) load only when used, so a second launch exits fast; tkinter is
# missing from some Linux Pythons.
# pylint: disable=import-outside-toplevel,import-error

import argparse
import contextlib
import json
import logging
import logging.handlers
import os
import socket
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path
from typing import Any

from vision_ai import __version__

log = logging.getLogger("vision_ai.desktop")
HOST = "127.0.0.1"
PORTS = range(8000, 8011)
STATIC = Path(__file__).with_name("static")
BLUE = "#2962ae"
INK = "#101b24"
MUTED = "#56666f"


# ---- folders -------------------------------------------------------------------------------
def default_data_dir() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
        return base / "VISION AI" / "data"
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "vision-ai"


def default_models_dir() -> Path:
    # Installed layout: <app>\python\pythonw.exe, <app>\app\vision_ai\..., <app>\models
    here = Path(__file__).resolve().parent
    for candidate in (here.parent.parent / "models", here.parent / "models", Path("models")):
        if candidate.is_dir():
            return candidate
    return here.parent / "models"


def setup_logging(data_dir: Path) -> Path:
    logs = data_dir / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    path = logs / "vision_ai.log"
    handler = logging.handlers.RotatingFileHandler(
        path, maxBytes=2_000_000, backupCount=3, encoding="utf-8"
    )
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(handler)
    if sys.stderr is not None:  # pythonw.exe has no console
        root.addHandler(logging.StreamHandler())
    return path


# ---- finding a running copy ----------------------------------------------------------------
def running_url(ports=PORTS, timeout: float = 0.6) -> str | None:
    """The address of a VISION AI dashboard already running on this PC, if any."""
    for port in ports:
        url = f"http://{HOST}:{port}"
        try:
            with urllib.request.urlopen(f"{url}/api/health", timeout=timeout) as r:
                if json.loads(r.read().decode("utf-8")).get("ok") is True:
                    return url
        except (OSError, ValueError):
            continue
    return None


def free_port(ports=PORTS) -> int | None:
    for port in ports:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind((HOST, port))
            except OSError:
                continue
            return port
    return None


# ---- the gate system -----------------------------------------------------------------------
class GateSystem:
    """Engine + dashboard server running in background threads of this process."""

    def __init__(self, data_dir: Path, models_dir: Path, port: int) -> None:
        self.data_dir, self.models_dir, self.port = data_dir, models_dir, port
        self.url = f"http://localhost:{port}"
        self.error: str | None = None
        self._server: Any = None  # uvicorn.Server, imported lazily
        self._thread: threading.Thread | None = None
        self._parts: tuple = ()

    def start(self) -> None:
        import uvicorn  # noqa: PLC0415

        from vision_ai.db import Database  # noqa: PLC0415
        from vision_ai.engine import Engine  # noqa: PLC0415
        from vision_ai.evidence import EvidenceStore, RetentionWorker  # noqa: PLC0415
        from vision_ai.server import create_app  # noqa: PLC0415

        db = Database(self.data_dir / "vision_ai.db")
        evidence = EvidenceStore(self.data_dir / "evidence")
        engine = Engine(db, evidence, model_dir=self.models_dir)
        retention = RetentionWorker(db, evidence, engine.get_settings)
        engine.start()
        retention.start()
        self._parts = (retention, engine, db)
        app = create_app(engine, data_dir=self.data_dir, retention=retention)
        config = uvicorn.Config(app, host=HOST, port=self.port, log_level="warning")
        self._server = uvicorn.Server(config)
        self._thread = threading.Thread(target=self._serve, name="dashboard", daemon=True)
        self._thread.start()

    def _serve(self) -> None:
        try:
            self._server.run()
        except Exception as exc:  # pylint: disable=broad-exception-caught  # shown in the window
            log.exception("dashboard server stopped")
            self.error = str(exc)

    def ready(self) -> bool:
        return bool(self._server and self._server.started)

    def failed(self) -> bool:
        """Started, but the server thread has ended."""
        return self._thread is not None and not self._thread.is_alive()

    def alive(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def stop(self) -> None:
        if self._server is not None:
            self._server.should_exit = True
        if self._thread is not None:
            self._thread.join(timeout=10)
        for name, part, method in zip(
            ("retention", "engine", "database"),
            self._parts,
            ("stop", "stop", "close"),
            strict=False,
        ):
            try:
                getattr(part, method)()
            except Exception:  # noqa: PERF203  # pylint: disable=broad-exception-caught
                log.exception("stopping %s failed", name)
        self._parts = ()


def wait_ready(system: GateSystem, timeout: float = 60.0) -> bool:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if system.ready():
            return True
        if not system.alive():
            return False
        time.sleep(0.1)
    return False


# ---- control window ------------------------------------------------------------------------
def control_window(system: GateSystem, log_path: Path) -> None:  # noqa: PLR0915 - one flat layout
    import tkinter as tk  # noqa: PLC0415
    from tkinter import messagebox  # noqa: PLC0415

    root = tk.Tk()
    root.title("VISION AI")
    root.configure(bg="white")
    root.resizable(False, False)
    icon = STATIC / "vision-ai.ico"
    if sys.platform == "win32" and icon.exists():
        with contextlib.suppress(tk.TclError):
            root.iconbitmap(default=str(icon))
    images = []  # keep references, Tk does not

    def picture(name: str, subsample: int = 1):
        try:
            img = tk.PhotoImage(file=str(STATIC / name))
        except tk.TclError:
            return None
        if subsample > 1:
            img = img.subsample(subsample)
        images.append(img)
        return img

    band = tk.Frame(root, bg=BLUE, padx=18, pady=10)
    band.pack(fill="x")
    srm = picture("srm-trichy-logo.png", 4)
    if srm:
        tk.Label(band, image=srm, bg=BLUE, bd=0).pack()
    body = tk.Frame(root, bg="white", padx=26, pady=16)
    body.pack(fill="both")
    logo = picture("vision-ai-logo.png")
    if logo:
        tk.Label(body, image=logo, bg="white").pack(pady=(0, 10))
    else:
        tk.Label(body, text="VISION AI", font=("Segoe UI", 20, "bold"), fg=INK, bg="white").pack()
    status = tk.Label(body, text="Starting…", font=("Segoe UI", 11, "bold"), fg=INK, bg="white")
    status.pack()
    detail = tk.Label(
        body,
        text="Loading the AI models. This takes a few seconds.",
        font=("Segoe UI", 9),
        fg=MUTED,
        bg="white",
        wraplength=340,
        justify="center",
    )
    detail.pack(pady=(2, 12))
    buttons = tk.Frame(body, bg="white")
    buttons.pack()

    def open_dashboard() -> None:
        webbrowser.open(system.url)

    def stop() -> None:
        if not messagebox.askyesno(
            "Stop VISION AI",
            "Stop VISION AI?\n\nCameras stop recording and no vehicles are logged until you "
            "start it again.",
            parent=root,
        ):
            return
        status.config(text="Stopping…")
        root.update_idletasks()
        system.stop()
        root.destroy()

    open_btn = tk.Button(
        buttons,
        text="Open dashboard",
        command=open_dashboard,
        state="disabled",
        bg=BLUE,
        fg="white",
        activebackground="#1d4fa8",
        activeforeground="white",
        relief="flat",
        padx=16,
        pady=6,
        font=("Segoe UI", 10, "bold"),
    )
    open_btn.pack(side="left", padx=6)
    tk.Button(
        buttons,
        text="Stop VISION AI",
        command=stop,
        relief="flat",
        bg="#eef1f4",
        padx=16,
        pady=6,
        font=("Segoe UI", 10),
    ).pack(side="left", padx=6)
    tk.Label(
        root,
        text=f"Version {__version__} · In collaboration with SRM TRP Engineering College",
        font=("Segoe UI", 8),
        fg=MUTED,
        bg="white",
    ).pack(pady=(0, 10))
    root.protocol("WM_DELETE_WINDOW", stop)

    opened = {"done": False}

    def poll() -> None:
        if system.ready():
            status.config(text="Running", fg="#17794c")
            detail.config(
                text=f"Dashboard: {system.url}\nOnly this computer can open it. "
                "Keep this window open while the gate is in use."
            )
            open_btn.config(state="normal")
            if not opened["done"]:
                opened["done"] = True
                open_dashboard()
        elif system.failed():
            status.config(text="Could not start", fg="#b3261e")
            detail.config(text=f"{system.error or 'The dashboard stopped.'}\nDetails: {log_path}")
            return
        root.after(500, poll)

    root.after(300, poll)
    root.mainloop()


def run_console(system: GateSystem, open_browser: bool) -> int:
    """Run without the control window until the server stops or Ctrl+C."""
    ok = wait_ready(system)
    print(f"VISION AI {'running at ' + system.url if ok else 'failed to start'}")
    if ok and open_browser:
        webbrowser.open(system.url)
    with contextlib.suppress(KeyboardInterrupt):
        while system.alive():
            time.sleep(0.5)
    return 0 if ok else 1


# ---- entry point ---------------------------------------------------------------------------
def message(title: str, text: str) -> None:
    """Show a message even when started without a console."""
    try:
        import tkinter as tk  # noqa: PLC0415
        from tkinter import messagebox  # noqa: PLC0415

        root = tk.Tk()
        root.withdraw()
        messagebox.showinfo(title, text, parent=root)
        root.destroy()
    except Exception:  # pylint: disable=broad-exception-caught  # no display or no Tk
        print(f"{title}: {text}")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="vision_ai.desktop", description=__doc__.splitlines()[0])
    p.add_argument("--data-dir", type=Path, default=None)
    p.add_argument("--models-dir", type=Path, default=None)
    p.add_argument("--no-window", action="store_true", help="no control window; Ctrl+C stops")
    p.add_argument("--no-browser", action="store_true", help="do not open the browser")
    args = p.parse_args(argv)
    data_dir = args.data_dir or default_data_dir()
    models_dir = args.models_dir or default_models_dir()
    log_path = setup_logging(data_dir)
    log.info("VISION AI %s starting; data %s, models %s", __version__, data_dir, models_dir)

    from vision_ai.instance import AlreadyRunningError, InstanceLock  # noqa: PLC0415

    url = running_url()
    if url:
        log.info("already running at %s", url)
        if not args.no_browser:
            webbrowser.open(url.replace(HOST, "localhost"))
        return 0
    lock = InstanceLock(data_dir)
    try:
        lock.acquire()
    except AlreadyRunningError:
        message("VISION AI", "VISION AI is already starting. The dashboard opens in a moment.")
        return 0
    try:
        port = free_port()
        if port is None:
            message(
                "VISION AI",
                "Ports 8000 to 8010 on this computer are all in use by other "
                "programs. Close one of them and start VISION AI again.",
            )
            return 2
        system = GateSystem(data_dir, models_dir, port)
        system.start()
        try:
            if args.no_window:
                return run_console(system, open_browser=not args.no_browser)
            try:
                control_window(system, log_path)
            except Exception:  # pylint: disable=broad-exception-caught  # e.g. no Tk available
                log.exception("control window unavailable; running without it")
                run_console(system, open_browser=not args.no_browser)
            return 0
        finally:
            system.stop()
    finally:
        lock.release()


if __name__ == "__main__":
    sys.exit(main())
