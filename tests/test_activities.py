"""Unit tests for the Temporal activities in `temporal/activities.py`.

Each activity is a thin async wrapper around a mock service plus
scenario-dependent failure logic. These tests exercise both happy paths
(scenarios that return a result) and failure paths (scenarios that raise
`ApplicationError`) without going through a full Temporal worker. Activities
that read `activity.info()` (e.g. for idempotency keys) are run via
`temporalio.testing.ActivityEnvironment`, which provides a fake activity
context; activities that don't can be awaited directly.

The mock services are module-level singletons so the `reset_mock_services`
fixture clears their mutable state between tests to keep them
order-independent.
"""

import pytest
from temporalio.exceptions import ApplicationError
from temporalio.testing import ActivityEnvironment

from fulfillment.activities import (
    charge_payment,
    check_and_reserve_inventory,
    refund_payment,
    restock_inventory,
    ship_product,
)
from fulfillment.constants import Scenario
from fulfillment.mock_services import inventory_service, payment_service

# Local copy of the demo cart. `fulfillment/workflows.py` defines `CART_ITEMS`
# but importing the workflows module from a unit test pulls in the whole
# Temporal sandbox plumbing; duplicating the three-item constant here keeps
# this file lightweight. The values match the design's "Data Models" section.
CART_ITEMS: list[dict] = [
    {"product_id": "quantum_core", "name": "QuantumCore Processor", "price": 299.99, "quantity": 1},
    {"product_id": "neural_sync",  "name": "NeuralSync Hub",        "price": 199.99, "quantity": 1},
    {"product_id": "photon_beam",  "name": "PhotonBeam Transmitter","price": 249.99, "quantity": 1},
]


@pytest.fixture(autouse=True)
def reset_mock_services(monkeypatch):
    """Clear singleton state and zero out demo-pacing delays."""
    monkeypatch.setattr("fulfillment.activities.ACTIVITY_DELAY_SECONDS", 0)
    monkeypatch.setattr("fulfillment.activities.HEARTBEAT_INTERVAL_SECONDS", 0)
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
# Happy paths
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_check_and_reserve_inventory_returns_non_empty_string():
    reservation_id = await check_and_reserve_inventory(CART_ITEMS)

    assert isinstance(reservation_id, str)
    assert reservation_id  # non-empty


@pytest.mark.asyncio
async def test_charge_payment_happy_returns_transaction_id():
    transaction_id = await ActivityEnvironment().run(charge_payment, 749.97, Scenario.HAPPY)

    assert isinstance(transaction_id, str)
    assert transaction_id


@pytest.mark.asyncio
async def test_charge_payment_shipping_failure_returns_transaction_id():
    """Charging is unaffected by the shipping-failure scenario; the failure
    surfaces later when `ship_product` is invoked, not here."""
    transaction_id = await ActivityEnvironment().run(
        charge_payment, 749.97, Scenario.SHIPPING_FAILURE
    )

    assert isinstance(transaction_id, str)
    assert transaction_id


@pytest.mark.asyncio
async def test_ship_product_happy_returns_tracking_number():
    tracking = await ActivityEnvironment().run(ship_product, "order-x", Scenario.HAPPY)

    assert isinstance(tracking, str)
    assert tracking


@pytest.mark.asyncio
async def test_ship_product_card_declined_returns_tracking_number():
    """Shipping is unaffected by the card-declined scenario; that failure
    surfaces in `charge_payment`, before shipping ever runs in the workflow."""
    tracking = await ActivityEnvironment().run(ship_product, "order-x", Scenario.CARD_DECLINED)

    assert isinstance(tracking, str)
    assert tracking


@pytest.mark.asyncio
async def test_refund_payment_returns_confirmation_string():
    confirmation = await ActivityEnvironment().run(refund_payment, "txn-x")

    assert isinstance(confirmation, str)
    assert confirmation


@pytest.mark.asyncio
async def test_restock_inventory_returns_none():
    # `restock_inventory` is the inventory compensation step; per Req 6.8 it
    # mutates the mock service and returns nothing.
    result = await restock_inventory("res-x", CART_ITEMS)

    assert result is None


# ---------------------------------------------------------------------------
# Failure paths
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_charge_payment_card_declined_raises_non_retryable_error():
    """`Scenario.CARD_DECLINED` must raise a non-retryable
    `CardDeclinedException` (Req 6.4)."""
    with pytest.raises(ApplicationError) as excinfo:
        await ActivityEnvironment().run(charge_payment, 749.97, Scenario.CARD_DECLINED)

    assert excinfo.value.type == "CardDeclinedException"
    assert excinfo.value.non_retryable is True


@pytest.mark.asyncio
async def test_ship_product_shipping_failure_raises_retryable_error():
    """`Scenario.SHIPPING_FAILURE` must raise a retryable `ShippingException`
    (Req 6.6, Req 7.4).

    The error must NOT be marked non-retryable so the workflow's
    `RetryPolicy(maximum_attempts=3)` can drive three attempts before the
    failure propagates and the saga rolls back.
    """
    with pytest.raises(ApplicationError) as excinfo:
        await ActivityEnvironment().run(ship_product, "order-x", Scenario.SHIPPING_FAILURE)

    assert excinfo.value.type == "ShippingException"
    assert excinfo.value.non_retryable is False
