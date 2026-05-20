"""Workflow integration tests for `OrderFulfillmentWorkflow`.

These tests exercise the workflow against a real Temporal test server via
`temporalio.testing.WorkflowEnvironment.start_time_skipping()`. Time skipping
lets the 30s `workflow.sleep` in the happy path resolve instantly, so the
suite runs in a few seconds rather than minutes.

This module owns the shared fixtures used by the per-scenario tests
(populated in tasks 8.2, 8.3, 8.4):

* `workflow_env` — yields a Temporal `Client` connected to a fresh
  time-skipping environment with a `Worker` registered for the workflow and
  all five activities on `task_queue="test-queue"`. The worker runs for the
  duration of the test via the `async with worker:` pattern.
* `reset_mock_services` (autouse) — clears the module-level singletons in
  `fulfillment.mock_services` so tests are order-independent.
"""

import pytest
import pytest_asyncio
from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Worker

from fulfillment.activities import (
    charge_payment,
    check_and_reserve_inventory,
    refund_payment,
    restock_inventory,
    ship_product,
)
from fulfillment.constants import Scenario
from fulfillment.mock_services import inventory_service, payment_service
from fulfillment.workflows import OrderFulfillmentWorkflow


@pytest.fixture(autouse=True)
def reset_mock_services(monkeypatch):
    """Clear singleton state and zero out demo-pacing delays.

    The inventory service holds reservations and stock; the payment service
    holds idempotency dedup caches. Both are module-level singletons, so
    without this fixture state from one test would leak into the next.
    Shipping is stateless and needs no reset.

    `ACTIVITY_DELAY_SECONDS` and `HEARTBEAT_INTERVAL_SECONDS` add a small
    sleep to each activity for visual effect in the Temporal Web UI; tests
    don't care about the timeline, so we patch them to 0 to keep the suite
    fast. `WorkflowEnvironment.start_time_skipping` only fast-forwards
    `workflow.sleep` and timers, not `asyncio.sleep` inside activities.
    """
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


@pytest_asyncio.fixture
async def workflow_env():
    """Yield a `Client` bound to a time-skipping `WorkflowEnvironment` plus a running `Worker`.

    `start_time_skipping()` boots a Java-based Temporal test server that
    fast-forwards through `workflow.sleep` calls, so the 30s durable timer in
    Scenario 1 resolves immediately. On first invocation the SDK downloads
    the test server binary into a per-user cache; subsequent runs reuse it.

    The worker is registered with the workflow and all five activities on
    `task_queue="test-queue"`, and runs for the duration of the test via the
    `async with worker:` context manager so it is shut down cleanly even if
    the test body raises.
    """
    async with await WorkflowEnvironment.start_time_skipping() as env:
        async with Worker(
            env.client,
            task_queue="test-queue",
            workflows=[OrderFulfillmentWorkflow],
            activities=[
                check_and_reserve_inventory,
                charge_payment,
                ship_product,
                refund_payment,
                restock_inventory,
            ],
        ):
            yield env.client


@pytest.mark.asyncio
async def test_scenario_1_happy_path(workflow_env):
    """Scenario 1 (happy path): the workflow runs to completion and the
    six expected Status_Steps appear in order.

    Validates: Requirements 10.1, 10.2, 10.3, 10.4, 10.5, 10.6, 10.7, 10.8

    The time-skipping environment fast-forwards through `workflow.sleep(30)`,
    so this test confirms the durable timer fires and `"package_shipped"` is
    appended without waiting 30 wall-clock seconds.
    """
    import uuid

    client = workflow_env
    workflow_id = f"test-scenario-1-{uuid.uuid4()}"

    handle = await client.start_workflow(
        OrderFulfillmentWorkflow.run,
        Scenario.HAPPY,
        id=workflow_id,
        task_queue="test-queue",
    )

    # Block until the workflow finishes. With time-skipping this is fast
    # because the 30s `workflow.sleep` resolves instantly.
    await handle.result()

    result = await handle.query(OrderFulfillmentWorkflow.get_order_status)

    # Req 10.6: terminal status is "completed".
    assert result["status"] == "completed", (
        f"expected status='completed', got {result['status']!r}; steps={result['steps']}"
    )
    # `current_step` is last set to "shipping_product" before `_append_status`
    # for "order_placed" / the durable timer / "package_shipped" — the
    # workflow does not reassign it after that point, so it stays
    # "shipping_product" on the completed workflow. (See workflows.py)
    assert result["current_step"] == "shipping_product", (
        f"expected current_step='shipping_product', got {result['current_step']!r}"
    )

    # Req 10.1–10.6: events appear in the documented order. Compare a prefix
    # so the test is robust to any additional trailing entries an
    # implementation might append; the contract is the ordering of the
    # canonical six.
    events = [step["event"] for step in result["steps"]]
    expected_prefix = [
        "processing",
        "inventory_reserved",
        "payment_charged",
        "shipping_product",
        "order_placed",
        "package_shipped",
    ]
    assert events[: len(expected_prefix)] == expected_prefix, (
        f"event order mismatch.\n  expected prefix: {expected_prefix}\n  actual events:   {events}"
    )

    # Req 10.7: no compensation actions ran on the happy path. The
    # compensation Status_Steps use events "refunded" and "restocked".
    assert "refunded" not in events, f"unexpected refund on happy path: {events}"
    assert "restocked" not in events, f"unexpected restock on happy path: {events}"


@pytest.mark.asyncio
async def test_scenario_2_shipping_failure(workflow_env):
    """Scenario 2 (shipping failure → full saga rollback): the workflow
    catches `ActivityError` after 3 ship_product attempts, runs both
    compensations in reverse insertion order (refund, then restock), and
    reaches a terminal `"failed"` state without re-raising.

    Validates: Requirements 7.4, 11.1, 11.2, 11.3, 11.4, 11.5, 11.6

    Time-skipping fast-forwards through the SDK retry backoffs (initial 2s,
    coefficient 2.0, max 3 attempts), so the test completes in seconds.
    """
    import uuid

    client = workflow_env
    workflow_id = f"test-scenario-2-{uuid.uuid4()}"

    handle = await client.start_workflow(
        OrderFulfillmentWorkflow.run,
        Scenario.SHIPPING_FAILURE,
        id=workflow_id,
        task_queue="test-queue",
    )

    # The workflow catches ActivityError internally and runs compensations,
    # so `result()` resolves normally rather than raising. (Req 11.6)
    await handle.result()

    result = await handle.query(OrderFulfillmentWorkflow.get_order_status)

    # Req 11.6: terminal status is "failed" (workflow completes normally
    # after catching ActivityError and running compensations).
    assert result["status"] == "failed", (
        f"expected status='failed', got {result['status']!r}; steps={result['steps']}"
    )

    steps = result["steps"]
    messages = [step["message"] for step in steps]
    events = [step["event"] for step in steps]

    # Req 11.1: the workflow appends "Shipping product..." exactly once
    # before invoking the ship_product activity. The 3 retry attempts are
    # driven by the SDK RetryPolicy and produce no additional status steps.
    shipping_attempts = [m for m in messages if m == "Shipping product..."]
    assert len(shipping_attempts) == 1, (
        f"expected exactly one 'Shipping product...' step, got {len(shipping_attempts)}; "
        f"messages={messages}"
    )

    # Req 11.2: after the 3 attempts are exhausted, the workflow appends
    # the "rolling back" error step.
    assert "✗ Shipping failed after 3 attempts — rolling back" in messages, (
        f"expected rollback announcement step missing; messages={messages}"
    )

    # Req 11.3, 11.4: both compensations ran, in reverse insertion order.
    # Compensations were inserted (1) restock when inventory was reserved,
    # then (2) refund when payment was charged. `_compensate` iterates in
    # reversed() order, so refund runs first, then restock.
    assert "↩ Payment refunded" in messages, (
        f"expected '↩ Payment refunded' step missing; messages={messages}"
    )
    assert "↩ Inventory restocked" in messages, (
        f"expected '↩ Inventory restocked' step missing; messages={messages}"
    )
    refund_idx = messages.index("↩ Payment refunded")
    restock_idx = messages.index("↩ Inventory restocked")
    assert refund_idx < restock_idx, (
        f"compensation order wrong: expected refund before restock, "
        f"got refund at {refund_idx} and restock at {restock_idx}; messages={messages}"
    )

    # Req 11.5: shipping never succeeded, so the "package_shipped" event
    # (appended only after the durable timer in the happy path) must not
    # appear. The "order_placed" success step likewise must not appear,
    # since it is only emitted after ship_product returns successfully.
    assert "package_shipped" not in events, (
        f"unexpected 'package_shipped' event on shipping-failure path; events={events}"
    )


@pytest.mark.asyncio
async def test_scenario_3_payment_declined(workflow_env):
    """Scenario 3 (payment declined → partial saga rollback): the workflow
    catches `ActivityError` after the non-retryable `CardDeclinedException`
    short-circuits the payment retry loop, runs only the restock
    compensation (refund must NOT run because the charge never succeeded),
    and reaches a terminal `"failed"` state.

    Validates: Requirements 7.5, 12.1, 12.2, 12.3, 12.4, 12.5, 12.6

    The activity raises `ApplicationError("Card declined",
    type="CardDeclinedException", non_retryable=True)` on the first attempt.
    The workflow's `PAYMENT_RETRY` lists `"CardDeclinedException"` in
    `non_retryable_error_types`, so the SDK does not retry — the workflow
    fails fast and proceeds straight to compensation. Time-skipping is not
    strictly required here (no long backoff to elide) but the shared fixture
    uses it for consistency with scenarios 1 and 2.
    """
    import uuid

    client = workflow_env
    workflow_id = f"test-scenario-3-{uuid.uuid4()}"

    handle = await client.start_workflow(
        OrderFulfillmentWorkflow.run,
        Scenario.CARD_DECLINED,
        id=workflow_id,
        task_queue="test-queue",
    )

    # The workflow catches ActivityError internally and runs the partial
    # rollback, so `result()` resolves normally. (Req 12.6)
    await handle.result()

    result = await handle.query(OrderFulfillmentWorkflow.get_order_status)

    # Req 12.6: terminal status is "failed".
    assert result["status"] == "failed", (
        f"expected status='failed', got {result['status']!r}; steps={result['steps']}"
    )

    steps = result["steps"]
    messages = [step["message"] for step in steps]
    events = [step["event"] for step in steps]
    types = [step["type"] for step in steps]

    # Req 12.1, 12.2: inventory was reserved successfully before the charge
    # failed, so the restock compensation must run. The compensation step
    # uses event "restocked" / message "↩ Inventory restocked".
    assert "restocked" in events, (
        f"expected 'restocked' event from inventory compensation; events={events}"
    )
    assert "↩ Inventory restocked" in messages, (
        f"expected '↩ Inventory restocked' compensation step missing; messages={messages}"
    )

    # Req 12.5: the charge never succeeded, so no refund compensation was
    # ever registered. The refund activity must NOT have been invoked.
    assert "↩ Payment refunded" not in messages, (
        f"unexpected refund on payment-declined path (charge never succeeded); "
        f"messages={messages}"
    )
    assert "refunded" not in events, (
        f"unexpected 'refunded' event on payment-declined path; events={events}"
    )

    # Req 12.3, 12.4: the workflow surfaces the activity's "Card declined"
    # cause to the user. The workflow appends `f"Order failed: {message}"`
    # (error type) where `message` is `exc.cause.message` from the
    # ApplicationError raised by `charge_payment` — so we expect a step
    # with type="error" whose message contains "Card declined".
    error_steps_with_cause = [
        (msg, typ) for msg, typ in zip(messages, types)
        if typ == "error" and "Card declined" in msg
    ]
    assert error_steps_with_cause, (
        f"expected an error-typed step containing 'Card declined'; "
        f"steps={list(zip(messages, types))}"
    )
    # And specifically the `Order failed: ...` step format the workflow uses.
    assert "Order failed: Card declined" in messages, (
        f"expected 'Order failed: Card declined' step missing; messages={messages}"
    )

    # Sanity: the charge never succeeded, so the post-charge success step
    # ("✓ Payment charged $749.97") and everything after it must not appear.
    assert "✓ Payment charged $749.97" not in messages, (
        f"unexpected payment-success step on declined path; messages={messages}"
    )
    assert "package_shipped" not in events, (
        f"unexpected 'package_shipped' event on declined path; events={events}"
    )
    assert "order_placed" not in events, (
        f"unexpected 'order_placed' event on declined path; events={events}"
    )
