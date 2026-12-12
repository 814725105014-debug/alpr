"""Registered vehicles (allow list / block list), the blocked-vehicle alert, CSV import/export,
and first-run setup of the administrator account from the gate PC."""
# pylint: disable=redefined-outer-name,import-outside-toplevel  # pytest fixtures

from __future__ import annotations

import queue
import time

import pytest
from fastapi.testclient import TestClient

from tests.test_api import H, PW, add_event, api  # noqa: F401 - re-used fixture
from vision_ai.db import Database
from vision_ai.engine import Engine
from vision_ai.evidence import EvidenceStore
from vision_ai.server import create_app
from vision_ai.vehicles import annotate, import_csv, parse_date


def test_registry_matches_trusted_uncertain_blocked_and_expired(tmp_path):
    db = Database(tmp_path / "v.db")
    db.upsert_vehicle("TN45AB1234", {"owner": "Dr. Kumar", "category": "staff"})
    db.upsert_vehicle("TN48Z9999", {"status": "blocked", "note": "stolen"})
    db.upsert_vehicle("TN45C1111", {"valid_until": time.time() - 60})
    ev = annotate(
        db,
        [
            {"plate": "TN45AB1234", "plate_candidate": "TN45AB1234"},
            {"plate": "", "plate_candidate": "TN48Z9999"},
            {"plate": "TN45C1111", "plate_candidate": "TN45C1111"},
            {"plate": "KA01AA0001", "plate_candidate": "KA01AA0001"},
            {"plate": "", "plate_candidate": ""},
        ],
    )
    assert ev[0]["registry"]["match"] == "registered"
    assert ev[0]["registry"]["certain"] is True
    assert ev[0]["registry"]["owner"] == "Dr. Kumar"
    # an uncertain reading may match the block list, but is flagged as not certain
    assert ev[1]["registry"]["match"] == "blocked"
    assert ev[1]["registry"]["certain"] is False
    assert ev[1]["registry"]["note"] == "stolen"
    assert ev[2]["registry"]["match"] == "expired"
    assert ev[3]["registry"]["match"] == "unregistered"
    assert ev[4]["registry"] is None
    assert db.count_vehicles() == {"allowed": 2, "blocked": 1}


def test_csv_import_reports_bad_lines_and_updates(tmp_path):
    db = Database(tmp_path / "v.db")
    text = (
        "Plate,Owner,Category,Department,Status,Valid_until\n"
        "tn 45 ab 1234,Kumar,staff,EEE,allowed,2030-06-30\n"
        "XX,Too short,staff,,,\n"
        "TN48Z9999,Ravi,student,CSE,blocked,\n"
        "TN45AB1234,Kumar S,,,,\n"
        "TN01A0001,Bad,teacher,,,\n"
    )
    out = import_csv(db, text, "admin")
    assert out["added"] == 2
    assert out["updated"] == 1
    assert out["error_count"] == 2
    v = db.get_vehicle("TN45AB1234")
    assert v["owner"] == "Kumar S"
    assert v["department"] == "EEE"
    assert v["valid_until"] == parse_date("2030-06-30")
    with pytest.raises(ValueError):
        import_csv(db, "name,owner\nx,y\n")


def test_vehicle_api_roles_and_export(api):  # noqa: F811
    client, db, _, evidence = api
    guard, op, admin = client("guard"), client("op"), client("admin")
    body = {"plate": "TN 45 AB 1234", "owner": "Dr. Kumar", "category": "staff"}
    assert guard.post("/api/vehicles", json=body, headers=H).status_code == 403
    r = op.post("/api/vehicles", json=body, headers=H)
    assert r.status_code == 200, r.text
    assert r.json()["plate"] == "TN45AB1234"
    # only an admin may block
    blocked = {"plate": "TN48Z9999", "status": "blocked", "note": "unpaid fine"}
    assert op.post("/api/vehicles", json=blocked, headers=H).status_code == 403
    assert admin.post("/api/vehicles", json=blocked, headers=H).status_code == 200
    assert (
        op.post(
            "/api/vehicles", json={"plate": "TN48Z9999", "status": "allowed"}, headers=H
        ).status_code
        == 403
    )
    assert op.post("/api/vehicles", json={"plate": "x"}, headers=H).status_code == 422
    listing = guard.get("/api/vehicles").json()
    assert listing["counts"] == {"allowed": 1, "blocked": 1}
    assert [v["plate"] for v in guard.get("/api/vehicles?q=kumar").json()["items"]] == [
        "TN45AB1234"
    ]
    # events carry the registry match
    add_event(db, evidence, plate="TN45AB1234", plate_candidate="TN45AB1234", status="accepted")
    item = guard.get("/api/events").json()["items"][0]
    assert item["registry"]["match"] == "registered"
    csv_text = op.get("/api/vehicles.csv").text
    assert "TN45AB1234" in csv_text and "Dr. Kumar" in csv_text
    assert op.delete("/api/vehicles/TN45AB1234", headers=H).status_code == 403
    assert admin.delete("/api/vehicles/TN45AB1234", headers=H).status_code == 200
    r = admin.post("/api/vehicles/import", json={"csv": "plate,owner\nTN45AB1234,K\n"}, headers=H)
    assert r.json()["added"] == 1


def test_blocked_vehicle_raises_alert(api):  # noqa: F811
    client, db, engine, _ = api
    client("admin").post(
        "/api/vehicles", json={"plate": "TN48Z9999", "status": "blocked"}, headers=H
    )
    q = engine.subscribe()
    engine.publish(
        {
            "type": "event",
            "event": {"id": "e1", "plate": "TN48Z9999", "plate_candidate": "TN48Z9999"},
        }
    )
    got = [q.get_nowait(), q.get_nowait()]
    with pytest.raises(queue.Empty):
        q.get_nowait()
    assert got[0]["type"] == "alert"
    assert got[0]["event"]["registry"]["match"] == "blocked"
    assert got[1]["event"]["registry"]["match"] == "blocked"


def test_first_run_setup_creates_admin_once(tmp_path, gate_scene):
    scene_cls, _, make_bundle = gate_scene
    db = Database(tmp_path / "v.db")
    engine = Engine(db, EvidenceStore(tmp_path / "ev"), bundle=make_bundle(scene_cls([])))
    c = TestClient(create_app(engine, data_dir=tmp_path))
    assert c.get("/api/setup").json()["needed"] is True
    short = c.post("/api/setup", json={"username": "admin", "password": "short"}, headers=H)
    assert short.status_code == 422
    r = c.post("/api/setup", json={"username": "admin", "password": PW}, headers=H)
    assert r.status_code == 200, r.text
    assert c.get("/api/me").json()["role"] == "admin"  # signed in straight away
    assert c.get("/api/setup").json()["needed"] is False
    again = c.post("/api/setup", json={"username": "evil", "password": PW}, headers=H)
    assert again.status_code == 409
    assert db.get_user("evil") is None
    engine.stop()


def test_static_branding_files_are_served(api):  # noqa: F811
    client, *_ = api
    c = client()
    for name in ("srm-trichy-logo.png", "vision-ai-logo.svg", "vision-ai-mark.svg", "favicon.png"):
        assert c.get(f"/static/{name}").status_code == 200, name
    assert c.get("/static/../db.py").status_code == 404
    assert c.get("/static/index.html").status_code == 404
