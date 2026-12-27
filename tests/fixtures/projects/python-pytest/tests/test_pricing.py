import pytest
from shop.pricing import add_tax, apply_discount


def test_apply_discount():
    assert apply_discount(100, 10) == pytest.approx(90)


def test_apply_discount_rejects_bad_percent():
    with pytest.raises(ValueError):
        apply_discount(100, 120)


def test_add_tax():
    assert add_tax(100, 0.1) == pytest.approx(110)
