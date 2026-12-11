"""Prototype entry store (kept for the upgrade path)."""

import time

from vision_ai.store import EntryStore


def test_add_list_search_newest_first():
    s = EntryStore()
    s.add("TN45AB1234", 0.9, valid=True, ts=100)
    s.add("MH12DE1433", 0.8, valid=True, ts=200)
    assert [e["plate"] for e in s.list()] == ["MH12DE1433", "TN45AB1234"]
    assert [e["plate"] for e in s.list(query="tn 45")] == ["TN45AB1234"]


def test_stats_count_unique_unverified_and_hourly():
    s = EntryStore()
    now = time.time()
    s.add("TN45AB1234", 1.0, valid=True, ts=now)
    s.add("TN45AB1234", 0.5, valid=True, ts=now)
    s.add("5AU5341", 0.9, valid=False, ts=now)
    st = s.stats(since=now - 60)
    assert st["total"] == 3 and st["unique"] == 2 and st["unverified"] == 1
    assert abs(st["avg_confidence"] - 0.8) < 1e-9
    assert sum(st["hourly"]) == 3 and len(st["hourly"]) == 24


def test_stats_ignore_older_entries():
    s = EntryStore()
    s.add("TN45AB1234", 0.9, ts=10)
    assert s.stats(since=100)["total"] == 0


def test_csv_has_header_and_rows():
    s = EntryStore()
    s.add("TN45AB1234", 0.9, valid=True, camera="Gate 1")
    lines = s.to_csv().strip().splitlines()
    assert (
        lines[0].startswith("id,time,plate") and "TN45AB1234" in lines[1] and "Gate 1" in lines[1]
    )


def test_persists_to_disk(tmp_path):
    p = tmp_path / "sub" / "x.db"
    EntryStore(p).add("TN45AB1234", 0.9)
    assert len(EntryStore(p).list()) == 1
