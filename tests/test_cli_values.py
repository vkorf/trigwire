"""How the CLI reads a set_param value: integer, fraction, or value label."""
import pytest

from trigwire.cli import _number_or_label


def test_integer_text_becomes_an_int():
    assert _number_or_label("100") == 100


def test_integer_text_keeps_the_int_type():
    assert type(_number_or_label("100")) is int


def test_fraction_text_becomes_a_float():
    assert _number_or_label("64.5") == 64.5


def test_label_text_stays_a_string():
    assert _number_or_label("BD Hard") == "BD Hard"


@pytest.mark.parametrize("text", ["nan", "NaN", "inf", "-inf", "Infinity", "1e999"])
def test_non_finite_number_text_stays_a_label(text):
    assert _number_or_label(text) == text
