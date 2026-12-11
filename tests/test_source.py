"""Camera address parsing and the reconnecting capture thread."""

# pylint: disable=redefined-outer-name,import-outside-toplevel,invalid-name  # pytest fixtures, scene names
import cv2
import numpy as np
import pytest

from vision_ai.source import CameraSource, check_source, describe_source, normalize_source


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("0", 0),
        (1, 1),
        ("192.168.1.7", "http://192.168.1.7:8080/video"),
        ("192.168.1.7:4747", "http://192.168.1.7:4747/video"),
        ("http://192.168.1.7:8080", "http://192.168.1.7:8080/video"),
        ("http://192.168.1.7:8080/", "http://192.168.1.7:8080/video"),
        ("http://192.168.1.7:8080/video", "http://192.168.1.7:8080/video"),
        ("rtsp://u:p@10.0.0.5:554/s1", "rtsp://u:p@10.0.0.5:554/s1"),
        ("demo", "demo"),
    ],
)
def test_normalize_source(raw, expected):
    assert normalize_source(raw) == expected


def test_describe_source_hides_passwords():
    assert "secret" not in describe_source("rtsp://admin:secret@10.0.0.5/s")
    assert describe_source(0) == "USB camera 0"


def test_phone_camera_over_wifi_connects_and_delivers_frames(phone_camera):
    """The 'IP webcam / mobile camera' case: bare ip:port is enough."""
    res = check_source(phone_camera, timeout=10)
    assert res["ok"], res
    assert (res["width"], res["height"]) == (320, 240)
    assert res["fps"] > 3


def test_source_streams_fresh_frames(phone_camera):
    cam = CameraSource(phone_camera).start()
    try:
        import time

        time.sleep(1.5)
        a = cam.latest()
        time.sleep(0.5)
        b = cam.latest()
        assert a is not None and b is not None and not np.array_equal(a, b)
        assert cam.status().connected
    finally:
        cam.stop()


def test_unreachable_camera_reports_error_not_crash():
    res = check_source("127.0.0.1:1", timeout=4)
    assert not res["ok"] and res["error"]


def test_video_file_source_loops(tmp_path):
    path = str(tmp_path / "clip.mp4")
    w = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"mp4v"), 20, (160, 120))
    for i in range(10):
        w.write(np.full((120, 160, 3), i * 20, np.uint8))
    w.release()
    res = check_source(path, timeout=10)
    assert res["ok"] and res["width"] == 160


def test_demo_source_always_works():
    assert check_source("demo", timeout=5)["ok"]
