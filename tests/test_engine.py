from decimal import Decimal

import pytest

from backend.engine import affordability, emi, load_policy


def test_interest_and_zero_rate():
    assert emi(100_000, 12, 12) == Decimal("8884.88")
    assert emi(240_000, 0, 24) == 10_000
    assert emi("1.01", 0, 2) == Decimal("0.51")


@pytest.mark.parametrize("inputs", [
    (0, 12, 12), (-1, 12, 12), (1, -1, 12), (1, 12, 0),
    (1, 12, 1.5), ("NaN", 12, 12), (10.001, 12, 12),
])
def test_invalid_terms(inputs):
    with pytest.raises(ValueError):
        emi(*inputs)


def test_capacity_and_policy_selection():
    v1 = load_policy("1.0")["POL-002"]["max"]
    v2 = load_policy("2.0")["POL-002"]["max"]
    assert affordability(30_000, 5000, 10_000, 0, 24, v1) == (50, 240_000)
    assert affordability(30_000, 5000, 10_000, 0, 24, v2) == (50, 204_000)
    assert affordability(30_000, 20_000, 10_000, 12, 24, v1) == (100, 0)
    with pytest.raises(ValueError):
        affordability(0, 0, 1, 12, 24, v1)
    with pytest.raises(ValueError):
        load_policy("../1.0")


def test_inverse_emi_stays_inside_cap():
    foir, limit = affordability(30_000, 5000, "10000.01", 12, 24, 50)
    assert foir > 50
    assert emi(limit, 12, 24) <= 10_000
