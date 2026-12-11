"""Turn a track's plate vote into one of three outcomes. Nothing uncertain is ever auto-accepted.

- accepted : every threshold met (format, confidence, weakest character, agreement, reads).
- rejected : readings exist but are too weak to be worth a reviewer's time. They are still stored,
             with the reason, so a reviewer can look at them via the status filter.
- pending  : everything in between, and passages where no plate could be read at all (the
             vehicle still passed, so a person should look at the photo).
"""

from __future__ import annotations

from dataclasses import dataclass

from vision_ai.config import RecognitionSettings
from vision_ai.voting import VoteResult


@dataclass
class Decision:
    status: str  # accepted | pending | rejected
    reasons: list[str]

    @property
    def reason(self) -> str:
        return "; ".join(self.reasons)


def decide(v: VoteResult, cfg: RecognitionSettings) -> Decision:
    if v.total == 0 or not v.plate:
        return Decision("pending", ["no plate could be read"])
    if v.confidence < cfg.reject_conf and v.support < cfg.min_reads:
        return Decision(
            "rejected",
            [f"OCR confidence {v.confidence:.2f} below reject level {cfg.reject_conf:.2f}"],
        )
    problems = []
    if cfg.require_valid_format and not v.valid:
        problems.append("does not match an Indian registration format")
    if v.confidence < cfg.accept_conf:
        problems.append(f"confidence {v.confidence:.2f} < {cfg.accept_conf:.2f}")
    if v.min_char_conf < cfg.min_char_conf:
        problems.append(f"weakest character {v.min_char_conf:.2f} < {cfg.min_char_conf:.2f}")
    if v.agreement < cfg.min_agreement:
        problems.append(f"readings disagree (agreement {v.agreement:.2f})")
    if v.support < cfg.min_reads:
        problems.append(f"only {v.support} matching reading(s), need {cfg.min_reads}")
    if problems:
        return Decision("pending", problems)
    return Decision("accepted", ["all recognition thresholds met"])
