"""Unit tests for the in-process mock services in `temporal/mock_services.py`.

These services are module-level singletons whose state would otherwise leak
between tests, so the `reset_services` fixture clears their mutable state
before every test to keep tests order-independent.
"""

import pytest

from fulfillment.mock_services import (
    inventory_service,
    payment_service,
    shipping_service,
)


@pytest.fixture(autouse=True)
def reset_services():
    """Clear singleton state before each test.

    Inventory: `_stock` and `_reservations` are mutated by `reserve`/`restock`.
    Payment: the idempotency caches `_charges` and `_refunds` accumulate
    across calls and would otherwise cause repeat-key tests to see stale ids.
    """
    inventory_service._stock.clear()
    inventory_service._reservations.clear()
    payment_service._charges.clear()
    payment_service._refunds.clear()
    yield
    inventory_service._stock.clear()
    inventory_service._reservations.clear()
    payment_service._charges.clear()
    payment_service._refunds.clear()


# ---------------------------------------------------------------------------
# Inventory
# ---------------------------------------------------------------------------


def test_reserve_then_restock_restores_stock_snapshot():
    """Reserve→restock symmetry: stock dict must equal the pre-reserve snapshot.

    Stock is pre-seeded so the snapshot already contains the relevant
    product_ids; otherwise lazy initialization would add new keys to `_stock`
    on reserve and the post-restock dict could not equal the original.
    """
    inventory_service._stock["quantum_core"] = 7
    inventory_service._stock["neural_sync"] = 5
    inventory_service._stock["photon_beam"] = 9
    snapshot = dict(inventory_service._stock)

    items = [
        {"product_id": "quantum_core", "quantity": 3},
        {"product_id": "neural_sync", "quantity": 2},
        {"product_id": "photon_beam", "quantity": 1},
    ]
    reservation_id = inventory_service.reserve(items)
    assert inventory_service._stock["quantum_core"] == 4  # 7 - 3
    assert inventory_service._stock["neural_sync"] == 3   # 5 - 2
    assert inventory_service._stock["photon_beam"] == 8   # 9 - 1

    inventory_service.restock(reservation_id, items)

    assert inventory_service._stock == snapshot
    assert reservation_id not in inventory_service._reservations


def test_reserve_lazy_initializes_new_product_to_ten_then_decrements():
    """First-seen product_ids start at 10; reserve decrements by quantity (Req 8.1, 8.2)."""
    items = [{"product_id": "brand_new_widget", "quantity": 3}]
    assert "brand_new_widget" not in inventory_service._stock

    inventory_service.reserve(items)

    assert inventory_service._stock["brand_new_widget"] == 10 - 3


def test_reserve_returns_non_empty_reservation_id_and_records_items():
    items = [{"product_id": "quantum_core", "quantity": 1}]
    reservation_id = inventory_service.reserve(items)

    assert isinstance(reservation_id, str)
    assert reservation_id  # non-empty
    assert inventory_service._reservations[reservation_id] == items


# ---------------------------------------------------------------------------
# Payment
# ---------------------------------------------------------------------------


def test_payment_charge_returns_txn_prefixed_string():
    txn = payment_service.charge(749.97, idempotency_key="wf-1:1")

    assert isinstance(txn, str)
    assert txn.startswith("txn-")
    assert len(txn) > len("txn-")


def test_payment_charge_is_idempotent():
    """Same idempotency key returns the same transaction id; different keys
    return different ids. Mirrors the contract real processors expose."""
    first = payment_service.charge(749.97, idempotency_key="wf-1:1")
    repeat = payment_service.charge(749.97, idempotency_key="wf-1:1")
    different = payment_service.charge(749.97, idempotency_key="wf-1:2")

    assert first == repeat
    assert first != different


def test_payment_refund_returns_refund_prefixed_string():
    refund_id = payment_service.refund("txn-anything", idempotency_key="wf-1:1")

    assert isinstance(refund_id, str)
    assert refund_id.startswith("refund-")
    assert len(refund_id) > len("refund-")


def test_payment_refund_is_idempotent():
    first = payment_service.refund("txn-x", idempotency_key="wf-1:1")
    repeat = payment_service.refund("txn-x", idempotency_key="wf-1:1")
    different = payment_service.refund("txn-x", idempotency_key="wf-1:2")

    assert first == repeat
    assert first != different


# ---------------------------------------------------------------------------
# Shipping
# ---------------------------------------------------------------------------


def test_shipping_ship_returns_track_prefixed_string():
    tracking = shipping_service.ship("order-abc123")

    assert isinstance(tracking, str)
    assert tracking.startswith("track-")
    assert len(tracking) > len("track-")
