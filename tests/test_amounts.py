import pytest

from app.validation import is_amount


@pytest.mark.parametrize("value", [0, 1500.5, 1_000_000_000])
def test_valid_amounts(value):
    assert is_amount(value)


@pytest.mark.parametrize("value", [-1, True, "100", None, float("inf"), float("nan"), 10**400])
def test_invalid_amounts(value):
    assert not is_amount(value)
