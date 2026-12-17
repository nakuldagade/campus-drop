"""Split arithmetic (ADR 0017): integer paise, shares always add up."""

from __future__ import annotations

from hypothesis import given
from hypothesis import strategies as st

from drop.services import split, tracking


@given(
    members=st.lists(st.integers(min_value=1, max_value=30000), min_size=1, max_size=8),
    to_pay=st.integers(min_value=0, max_value=200000),
)
def test_shares_add_up_to_the_amount_paid(members: list[int], to_pay: int) -> None:
    items = [split.CartItemFigure(f"i{n}", price) for n, price in enumerate(members)]
    quantities = {f"m{n}": {f"i{n}": 1} for n in range(len(members))}
    shares, _ = split.compute_split(items, quantities, to_pay, "m0")
    assert sum(s.amount_due_paise for s in shares) == to_pay
    assert {s.member_id for s in shares} == set(quantities)
    for share in shares:
        assert share.amount_due_paise == (
            share.items_subtotal_paise + share.extras_share_signed_paise
        )


def test_tracking_status_mapping() -> None:
    assert tracking.target_status("PLACED", "Preparing") == "TRACKING"
    assert tracking.target_status("TRACKING", "Delivered") == "AT_POINT"
    assert tracking.target_status("TRACKING", "CANCELLED") == "CANCELLED"
    assert tracking.target_status("TRACKING", "Preparing") is None
    assert tracking.target_status("HANDED_OVER", "Delivered") is None
