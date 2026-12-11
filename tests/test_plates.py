"""Indian plate normalisation and validation."""

import pytest

from vision_ai.plates import (
    correct_indian,
    format_plate,
    is_valid_indian,
    mean_confidence,
    normalize,
)


@pytest.mark.parametrize(
    "raw,expected", [("tn 45 ab-1234", "TN45AB1234"), (" mh12 de 1433 ", "MH12DE1433"), ("", "")]
)
def test_normalize(raw, expected):
    assert normalize(raw) == expected


@pytest.mark.parametrize(
    "plate", ["TN45AB1234", "TN45A1234", "MH12DE1433", "DL1CAB1234", "22BH1234AA"]
)
def test_valid_indian(plate):
    assert is_valid_indian(plate)


@pytest.mark.parametrize("plate", ["5AU5341", "XX45AB1234", "TN45AB123", "HELLO", ""])
def test_invalid_indian(plate):
    assert not is_valid_indian(plate)


@pytest.mark.parametrize(
    "ocr,fixed",
    [
        ("TN45AB1Z34", "TN45AB1234"),  # Z read where a digit belongs
        ("TN45ABI234", "TN45AB1234"),  # I read as 1
        ("TN45A81234", "TN45AB1234"),  # 8 read as B in the letter slot
        ("TN45AB1234", "TN45AB1234"),  # already fine: untouched
    ],
)
def test_correct_indian_repairs_lookalikes(ocr, fixed):
    assert correct_indian(ocr) == fixed


def test_correct_indian_leaves_foreign_plates_alone():
    assert correct_indian("5AU5341") == "5AU5341"


def test_correct_indian_never_invents_a_valid_plate_from_wrong_state():
    assert correct_indian("ZZ45AB1234") == "ZZ45AB1234"


def test_format_plate():
    assert format_plate("TN45AB1234") == "TN 45 AB 1234"
    assert format_plate("22BH1234AA") == "22 BH 1234 AA"
    assert format_plate("5AU5341") == "5AU5341"


def test_mean_confidence_accepts_float_list_or_none():
    assert mean_confidence(0.9) == 0.9
    assert mean_confidence([0.5, 1.0]) == 0.75
    assert mean_confidence([]) == 0.0
    assert mean_confidence(None) == 0.0


def test_valid_looking_plates_are_never_rewritten():
    # TN4SAB1234 is a legal shape (1-digit district, 3-letter series): a human checks it.
    assert correct_indian("TN4SAB1234") == "TN4SAB1234"
