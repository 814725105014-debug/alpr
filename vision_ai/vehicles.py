"""Registered vehicles: the campus allow list and block list.

Every event shown in the dashboard is matched against this list:

- ``registered``: the plate belongs to a known vehicle (staff, student, visitor pass, ...);
- ``blocked``: the plate is on the block list; the dashboard raises an alarm;
- ``expired``: the vehicle is known but its pass ran out;
- ``unregistered``: a trusted plate that is not on the list.

A match on an *uncertain* reading (``plate_candidate`` only) is reported with ``certain=False``,
so the guard checks the photo before acting. An uncertain reading is never shown as a confirmed
registration.
"""

from __future__ import annotations

import csv
import io
import time
from datetime import datetime
from typing import TYPE_CHECKING

from vision_ai.db import VEHICLE_CATEGORIES, VEHICLE_STATUSES
from vision_ai.plates import normalize

if TYPE_CHECKING:
    from vision_ai.db import Database

CSV_COLUMNS = (
    "plate",
    "owner",
    "category",
    "department",
    "phone",
    "vehicle_type",
    "status",
    "note",
    "valid_until",
)
MAX_IMPORT_ROWS = 20000


def _match(entry: dict, certain: bool, now: float) -> dict:
    expired = entry.get("valid_until") is not None and entry["valid_until"] < now
    if entry["status"] == "blocked":
        kind = "blocked"
    elif expired:
        kind = "expired"
    else:
        kind = "registered"
    return {
        "match": kind,
        "certain": certain,
        "plate": entry["plate"],
        "owner": entry["owner"],
        "category": entry["category"],
        "department": entry["department"],
        "note": entry["note"] if kind == "blocked" else "",
        "valid_until": entry.get("valid_until"),
    }


def annotate(db: Database, events: list[dict], now: float | None = None) -> list[dict]:
    """Add a ``registry`` field to each event (in place) and return the list."""
    if not events:
        return events
    now = time.time() if now is None else now
    known = db.vehicles_for(
        p for e in events for p in (e.get("plate") or "", e.get("plate_candidate") or "")
    )
    for e in events:
        trusted, candidate = e.get("plate") or "", e.get("plate_candidate") or ""
        if trusted and trusted in known:
            e["registry"] = _match(known[trusted], True, now)
        elif candidate and candidate in known:
            e["registry"] = _match(known[candidate], False, now)
        elif trusted:
            e["registry"] = {"match": "unregistered", "certain": True, "plate": trusted}
        else:
            e["registry"] = None
    return events


def clean_fields(raw: dict) -> dict:
    """Validate and tidy the editable fields of a vehicle (raises ValueError)."""
    out: dict = {}
    for key in ("owner", "department", "phone", "vehicle_type", "note"):
        if key in raw and raw[key] is not None:
            value = str(raw[key]).strip()
            if len(value) > (300 if key == "note" else 80):
                raise ValueError(f"{key} is too long")
            out[key] = value
    if raw.get("category") is not None:
        cat = str(raw["category"]).strip().lower() or "other"
        if cat not in VEHICLE_CATEGORIES:
            raise ValueError(f"category must be one of: {', '.join(VEHICLE_CATEGORIES)}")
        out["category"] = cat
    if raw.get("status") is not None:
        status = str(raw["status"]).strip().lower() or "allowed"
        if status not in VEHICLE_STATUSES:
            raise ValueError("status must be allowed or blocked")
        out["status"] = status
    if "valid_until" in raw:
        out["valid_until"] = parse_date(raw["valid_until"])
    return out


def parse_date(value) -> float | None:
    """A pass expiry: epoch seconds, or YYYY-MM-DD / DD-MM-YYYY (end of that day)."""
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip()
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y"):
        try:
            day = datetime.strptime(text, fmt)
        except ValueError:
            continue
        return day.replace(hour=23, minute=59, second=59).timestamp()
    raise ValueError(f"'{text}' is not a date (use YYYY-MM-DD)")


def clean_plate(value: str) -> str:
    plate = normalize(value or "")
    if not 4 <= len(plate) <= 12:
        raise ValueError("a plate number has 4 to 12 letters and digits")
    return plate


def import_csv(db: Database, text: str, user: str = "") -> dict:
    """Add or update vehicles from CSV text. Returns counts and per-line errors."""
    reader = csv.DictReader(io.StringIO(text.lstrip("﻿")))
    if not reader.fieldnames or "plate" not in [f.strip().lower() for f in reader.fieldnames]:
        raise ValueError("the first line must name the columns and include 'plate'")
    added = updated = 0
    errors: list[str] = []
    for line, raw_row in enumerate(reader, start=2):
        if line - 1 > MAX_IMPORT_ROWS:
            errors.append(f"stopped after {MAX_IMPORT_ROWS} rows")
            break
        row = {(k or "").strip().lower(): (v or "").strip() for k, v in raw_row.items()}
        if not any(row.values()):
            continue
        try:
            plate = clean_plate(row.get("plate", ""))
            fields = clean_fields({k: v for k, v in row.items() if k in CSV_COLUMNS and v != ""})
        except ValueError as exc:
            errors.append(f"line {line}: {exc}")
            continue
        existed = db.get_vehicle(plate) is not None
        db.upsert_vehicle(plate, fields, user)
        if existed:
            updated += 1
        else:
            added += 1
    return {"added": added, "updated": updated, "errors": errors[:50], "error_count": len(errors)}


def export_csv(db: Database) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(CSV_COLUMNS)
    for v in db.list_vehicles():
        until = v.get("valid_until")
        writer.writerow(
            [
                v["plate"],
                *(_safe(v[k]) for k in CSV_COLUMNS[1:-1]),
                datetime.fromtimestamp(until).strftime("%Y-%m-%d") if until else "",
            ]
        )
    return buf.getvalue()


def _safe(value) -> str:
    """Stop spreadsheet apps from running a cell as a formula."""
    text = "" if value is None else str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@") else text
