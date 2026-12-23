"""GATE-09: the server and the page read a mobile number the same way (frontend/src/utils/phone.ts has the same rule)."""
import json
from pathlib import Path

import pytest

from app.sru_agent.tools import clean_phone

CASES = json.loads((Path(__file__).parents[2] / "frontend" / "scripts" / "phoneCases.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("text", CASES["accepted"])
def test_every_supported_way_to_write_a_number_gives_the_same_ten_digits(text):
    assert clean_phone(text) == "9876543210"


@pytest.mark.parametrize("text,number", CASES["other_numbers"].items())
def test_a_number_that_starts_with_91_is_read_whole(text, number):
    assert clean_phone(text) == number


@pytest.mark.parametrize("text", CASES["refused"])
def test_an_unclear_number_is_refused_and_never_cut_to_ten_digits(text):
    assert clean_phone(text) is None
