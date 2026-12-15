from datetime import date

import pytest

from gcc.core import code128, dates, money
from gcc.core.rules import BillingError, ItemInput, status_after_delivery, validate_items


@pytest.mark.parametrize(
    "today, kind, expected",
    [
        (date(2026, 12, 14), "mes", (date(2026, 12, 1), date(2027, 1, 1))),  # el error de la v1
        (date(2026, 12, 14), "mes_pasado", (date(2026, 11, 1), date(2026, 12, 1))),
        (date(2027, 1, 10), "mes_pasado", (date(2026, 12, 1), date(2027, 1, 1))),
        (date(2024, 2, 29), "mes", (date(2024, 2, 1), date(2024, 3, 1))),
        (date(2024, 3, 31), "mes_pasado", (date(2024, 2, 1), date(2024, 3, 1))),
        (date(2026, 12, 14), "semana", (date(2026, 12, 14), date(2026, 12, 21))),
        (date(2026, 12, 20), "semana_pasada", (date(2026, 12, 7), date(2026, 12, 14))),
        (date(2027, 1, 1), "ayer", (date(2026, 12, 31), date(2027, 1, 1))),
        (date(2026, 6, 1), "ano_pasado", (date(2025, 1, 1), date(2026, 1, 1))),
    ],
)
def test_date_ranges(today, kind, expected):
    assert dates.date_range(kind, today) == expected


def test_every_range_valid_all_year():
    d = date(2024, 1, 1)
    while d.year < 2026:
        for kind in dates.RANGE_LABELS:
            start, end = dates.date_range(kind, d)
            assert start < end
        d = date.fromordinal(d.toordinal() + 1)


def test_custom_range_and_legacy_parse():
    assert dates.custom_range(date(2026, 1, 1), date(2026, 1, 1)) == (date(2026, 1, 1), date(2026, 1, 2))
    with pytest.raises(ValueError):
        dates.custom_range(date(2026, 1, 2), date(2026, 1, 1))
    assert dates.parse_legacy("28/08/2024 21:35").hour == 21
    assert dates.parse_legacy("28/08/2024").day == 28
    assert dates.parse_legacy("basura") is None


def test_money():
    assert money.fmt(1234567) == "$1.234.567"
    assert money.fmt(-500) == "-$500"
    assert money.parse("$ 12.500") == 12500
    assert money.parse("") == 0
    assert money.parse("-1.000") == -1000


def test_code128():
    assert len(code128._PATTERNS) == 107
    assert all(sum(map(int, p)) == 11 for p in code128._PATTERNS[:106])
    text = "S2-2113"
    mods = code128.encode(text)
    assert len(mods) == 11 * (len(text) + 3) + 2
    assert mods.startswith(code128._modules(104)) and mods.endswith("1100011101011")
    vals = [ord(c) - 32 for c in "Wikipedia"]
    assert code128.checksum(vals) == (104 + sum(i * v for i, v in enumerate(vals, 1))) % 103


def test_rules():
    assert validate_items([ItemInput(1, "Lavado", "x", 100), ItemInput(2, "Tintura", "", 50)]) == 150
    with pytest.raises(BillingError):
        validate_items([])
    with pytest.raises(BillingError):
        validate_items([ItemInput(0, "Lavado", "", 100)])
    assert status_after_delivery(3, 0) == "PENDING"
    assert status_after_delivery(3, 1) == "PARTIAL"
    assert status_after_delivery(3, 3) == "DELIVERED"
