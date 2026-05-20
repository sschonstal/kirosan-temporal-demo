"""Temporal activities for the order fulfillment demo."""

import asyncio

from temporalio import activity
from temporalio.exceptions import ApplicationError

from fulfillment.constants import Scenario
from fulfillment.mock_services import inventory_service, payment_service, shipping_service


ACTIVITY_DELAY_SECONDS: float = 1.0
HEARTBEAT_INTERVAL_SECONDS: float = 1.0


@activity.defn
async def check_and_reserve_inventory(items: list[dict]) -> str:
    await asyncio.sleep(ACTIVITY_DELAY_SECONDS)
    return inventory_service.reserve(items)


@activity.defn
async def charge_payment(amount: float, scenario: Scenario) -> str:
    if scenario == Scenario.CARD_DECLINED:
        raise ApplicationError(
            "Card declined",
            type="CardDeclinedException",
            non_retryable=True,
        )
    await asyncio.sleep(ACTIVITY_DELAY_SECONDS)
    info = activity.info()
    idempotency_key = f"{info.workflow_id}:{info.activity_id}"
    return payment_service.charge(amount, idempotency_key=idempotency_key)


@activity.defn
async def ship_product(order_id: str, scenario: Scenario) -> str:
    if scenario == Scenario.SHIPPING_FAILURE:
        raise ApplicationError("Carrier API timeout", type="ShippingException")
    for stage in ("label_generated", "manifest_submitted", "pickup_confirmed"):
        await asyncio.sleep(HEARTBEAT_INTERVAL_SECONDS)
        activity.heartbeat(stage)
    return shipping_service.ship(order_id)


@activity.defn
async def refund_payment(transaction_id: str) -> str:
    await asyncio.sleep(ACTIVITY_DELAY_SECONDS)
    info = activity.info()
    idempotency_key = f"{info.workflow_id}:{info.activity_id}"
    return payment_service.refund(transaction_id, idempotency_key=idempotency_key)


@activity.defn
async def restock_inventory(reservation_id: str, items: list[dict]) -> None:
    await asyncio.sleep(ACTIVITY_DELAY_SECONDS)
    inventory_service.restock(reservation_id, items)
