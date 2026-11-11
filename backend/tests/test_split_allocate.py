import pytest
from fastapi import HTTPException

from app.services.split_payment import SplitPart, allocate


def P(mode, amt, led=1):
    return SplitPart(mode, amt, led)


def test_cash_then_upi_over_two_bills():
    out = allocate([P("CASH", 3300, 19), P("UPI", 1200, 59)], [2250, 2250])
    assert [[(p.mode, p.amount) for p in b] for b in out] == [[("CASH", 2250.0)], [("CASH", 1050.0), ("UPI", 1200.0)]]
    assert out[1][0].led_id == 19 and out[1][1].led_id == 59


def test_single_bill_keeps_all_parts():
    out = allocate([P("CASH", 100), P("UPI", 50)], [150])
    assert [(p.mode, p.amount) for p in out[0]] == [("CASH", 100.0), ("UPI", 50.0)]


def test_paise_do_not_drift():
    out = allocate([P("CASH", 0.1), P("UPI", 0.2)], [0.1, 0.2])
    assert [[p.amount for p in b] for b in out] == [[0.1], [0.2]]


def test_totals_must_match():
    with pytest.raises(HTTPException):
        allocate([P("CASH", 100)], [60, 60])
