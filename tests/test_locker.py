"""Single-instance lock."""

from vision_ai.locker import LockConfig, PlateLocker


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def make(**kw):
    clock = Clock()
    return PlateLocker(LockConfig(**kw), clock=clock), clock


def test_locks_after_enough_identical_reads():
    lk, _ = make(min_reads=3)
    assert lk.feed("TN45AB1234", 0.9) is None
    assert lk.feed("TN45AB1234", 0.9) is None
    locked = lk.feed("TN45AB1234", 0.9)
    assert locked and locked.plate == "TN45AB1234" and locked.reads == 3


def test_different_plates_do_not_pool_reads():
    lk, _ = make(min_reads=3)
    for p in ("TN45AB1234", "TN45AB1235", "TN45AB1236"):
        assert lk.feed(p, 0.9) is None


def test_low_confidence_never_locks():
    lk, _ = make(min_reads=2, min_confidence=0.7)
    assert lk.feed("TN45AB1234", 0.5) is None
    assert lk.feed("TN45AB1234", 0.5) is None
    assert lk.feed("TN45AB1234", 0.5) is None


def test_reads_outside_window_expire():
    lk, clock = make(min_reads=3, window_s=4)
    lk.feed("TN45AB1234", 0.9)
    lk.feed("TN45AB1234", 0.9)
    clock.t += 10
    assert lk.feed("TN45AB1234", 0.9) is None  # first two aged out


def test_cooldown_blocks_duplicate_entry_then_allows_again():
    lk, clock = make(min_reads=1, cooldown_s=60)
    assert lk.feed("TN45AB1234", 0.9)
    clock.t += 30
    assert lk.feed("TN45AB1234", 0.9) is None  # same vehicle still in view
    clock.t += 40
    assert lk.feed("TN45AB1234", 0.9)  # came back later


def test_empty_plate_ignored_and_reset_clears_cooldown():
    lk, _ = make(min_reads=1, cooldown_s=60)
    assert lk.feed("", 0.9) is None
    assert lk.feed("TN45AB1234", 0.9)
    lk.reset()
    assert lk.feed("TN45AB1234", 0.9)
