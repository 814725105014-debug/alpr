"""Desktop launcher helpers (the control window itself needs a display and is checked by hand)."""

import socket

from vision_ai import desktop


def test_default_folders(monkeypatch, tmp_path):
    monkeypatch.setattr(desktop.sys, "platform", "win32")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert desktop.default_data_dir() == tmp_path / "VISION AI" / "data"
    monkeypatch.setattr(desktop.sys, "platform", "linux")
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    assert desktop.default_data_dir() == tmp_path / "vision-ai"


def test_free_port_skips_ports_in_use():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as busy:
        busy.bind((desktop.HOST, 0))
        taken = busy.getsockname()[1]
        assert desktop.free_port([taken]) is None
        assert desktop.free_port([taken, taken + 1]) in (taken + 1, None)


def test_nothing_running_on_a_closed_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind((desktop.HOST, 0))
        port = s.getsockname()[1]
    assert desktop.running_url([port], timeout=0.2) is None


def test_logging_goes_to_the_data_folder(tmp_path):
    path = desktop.setup_logging(tmp_path)
    assert path == tmp_path / "logs" / "vision_ai.log"
    assert path.parent.is_dir()


def teardown_module():
    import logging

    root = logging.getLogger()
    for handler in list(root.handlers):
        if getattr(handler, "baseFilename", "").endswith("vision_ai.log"):
            root.removeHandler(handler)
            handler.close()
