"""API integration tests for the Temporal-backed checkout endpoints.

These tests exercise the FastAPI routes in `backend.app` end-to-end against
a real (in-process) Temporal test server provided by
`temporalio.testing.WorkflowEnvironment.start_time_skipping()`. The test
fixture wires the FastAPI app's module-level Temporal client to the test
environment's client so the routes do not attempt to dial
`localhost:7233` from inside the test process.

Why monkeypatch `backend.app._temporal_client` instead of using
`app.dependency_overrides`?
The route handlers in `backend/app.py` call `await get_temporal_client()`
directly (not via FastAPI's `Depends(...)` machinery), so
`dependency_overrides` would never be consulted. Replacing the cached
module-level `_temporal_client` is the correct seam: the `is None` check
in `get_temporal_client()` short-circuits and returns the test client.

Why `httpx.AsyncClient` instead of `fastapi.testclient.TestClient`?
The Temporal `Worker` started by the fixture polls the test server on
the test's event loop. Using a synchronous `TestClient` would block that
loop while the request is in flight, so workflow tasks would never get
picked up and queries against an in-progress workflow would time out.
`httpx.AsyncClient` over an `ASGITransport` runs the FastAPI handler on
the same event loop as the worker, so activity execution and the
incoming HTTP request can interleave naturally.
"""

import asyncio
import re

import httpx
import pytest
import pytest_asyncio
from httpx import ASGITransport
from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Worker

from backend import app as backend_app
from backend.app import app
from fulfillment.activities import (
    charge_payment,
    check_and_reserve_inventory,
    refund_payment,
    restock_inventory,
    ship_product,
)
from fulfillment.constants import TASK_QUEUE
from fulfillment.mock_services import inventory_service, payment_service
from fulfillment.workflows import OrderFulfillmentWorkflow


@pytest.fixture(autouse=True)
def reset_mock_services(monkeypatch):
    """Clear singleton state and zero out demo-pacing delays.

    The inventory service holds reservations and stock; the payment service
    holds idempotency dedup caches. Both are module-level singletons, so
    without this fixture state from one test would leak into the next.
    Shipping is stateless and needs no reset.

    The activity-level `asyncio.sleep` calls (paced by
    `ACTIVITY_DELAY_SECONDS` and `HEARTBEAT_INTERVAL_SECONDS`) exist for
    visual effect in the Temporal Web UI. Time-skipping does not skip
    them, so we patch them to 0 in tests.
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
async def api_client():
    """Yield `(httpx.AsyncClient, temporal_client)` wired to a time-skipping env.

    On entry:
    1. Start a `WorkflowEnvironment.start_time_skipping()` so the 30s
       `workflow.sleep` in the happy-path workflow resolves instantly.
    2. Start a `Worker` registered with `OrderFulfillmentWorkflow` and the
       five activities on `task_queue="order-fulfillment"` (matching the
       task queue that `POST /api/checkout` schedules workflows on).
    3. Monkeypatch `backend.app._temporal_client` to the env's client so
       the route handlers' `get_temporal_client()` returns it instead of
       dialing `localhost:7233`.
    4. Yield a `(httpx.AsyncClient, env.client)` tuple — the
       `AsyncClient` for making HTTP requests against the FastAPI app
       in-process via `ASGITransport`, and `env.client` for direct
       inspection of workflows from the test body.

    On exit: the worker, environment, and `AsyncClient` are all shut down
    cleanly, and the original `_temporal_client` value is restored.
    """
    async with await WorkflowEnvironment.start_time_skipping() as env:
        async with Worker(
            env.client,
            task_queue=TASK_QUEUE,
            workflows=[OrderFulfillmentWorkflow],
            activities=[
                check_and_reserve_inventory,
                charge_payment,
                ship_product,
                refund_payment,
                restock_inventory,
            ],
        ):
            old_client = backend_app._temporal_client
            backend_app._temporal_client = env.client
            try:
                transport = ASGITransport(app=app)
                async with httpx.AsyncClient(
                    transport=transport, base_url="http://test"
                ) as test_client:
                    yield test_client, env.client
            finally:
                backend_app._temporal_client = old_client


# ---------------------------------------------------------------------------
# Per-endpoint test bodies (tasks 10.2 - 10.5)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_post_checkout_invalid_scenario_returns_422(api_client):
    """POST /api/checkout with a value outside the `Scenario` enum returns
    HTTP 422 from Pydantic's request validation.

    Validates: Requirement 3.4 — the Checkout_API rejects any `scenario`
    value other than the documented members (`happy`, `shipping_failure`,
    `card_declined`) with a descriptive error.
    """
    test_client, _ = api_client

    response = await test_client.post("/api/checkout", json={"scenario": "haphazard"})

    assert response.status_code == 422, (
        f"expected 422, got {response.status_code}; body={response.text}"
    )
    body = response.json()
    assert "detail" in body, f"missing 'detail' in response body: {body}"
    # Pydantic's validation error structure: a list of errors, each with a
    # `loc` path pointing to the offending field. Confirm the failure was
    # attributed to `scenario` rather than something incidental.
    detail = body["detail"]
    assert any("scenario" in str(err.get("loc", [])) for err in detail), (
        f"validation error not attributed to 'scenario' field: {detail!r}"
    )


@pytest.mark.asyncio
async def test_post_checkout_starts_workflow(api_client):
    """POST /api/checkout starts an OrderFulfillmentWorkflow on the
    `order-fulfillment` task queue and returns the matching ids.

    Validates: Requirements 3.2, 3.3, 3.6.

    The order_id pattern is `order-<uuid4>`, where uuid4 stringifies as
    eight-four-four-four-twelve hex chars separated by hyphens. The
    workflow_id field is set from `handle.id`, which the Checkout_API
    initializes to the same value as `order_id`, so the two SHALL match.
    """
    test_client, temporal_client = api_client

    response = await test_client.post("/api/checkout", json={"scenario": "happy"})

    assert response.status_code == 200, (
        f"expected 200, got {response.status_code}; body={response.text}"
    )
    body = response.json()
    assert set(body.keys()) >= {"order_id", "workflow_id"}, (
        f"missing required keys; got {list(body.keys())}"
    )

    order_id = body["order_id"]
    workflow_id = body["workflow_id"]

    # Req 3.2: workflow id matches the documented `order-<uuid4>` pattern.
    uuid_re = re.compile(
        r"^order-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$"
    )
    assert uuid_re.match(order_id), (
        f"order_id {order_id!r} does not match expected pattern"
    )
    # Req 3.3: workflow_id equals order_id in the response payload.
    assert workflow_id == order_id, (
        f"workflow_id {workflow_id!r} does not equal order_id {order_id!r}"
    )

    # Req 3.6: the workflow actually exists in the Temporal test
    # environment under that id. `get_workflow_handle` is non-throwing —
    # it just returns a handle bound to the id — so confirm the workflow
    # is real by issuing a query against it through the same env client.
    handle = temporal_client.get_workflow_handle(order_id)
    assert handle.id == order_id
    status = await handle.query(OrderFulfillmentWorkflow.get_order_status)
    assert "status" in status, (
        f"query against {order_id!r} did not return a status payload: {status!r}"
    )


@pytest.mark.asyncio
async def test_get_order_status_returns_query_result(api_client):
    """GET /api/order-status/{order_id} returns the workflow query payload.

    Validates: Requirement 4.2 — the Order_Status_API returns 200 with a
    JSON body of shape `{"status", "current_step", "steps"}` where each
    `steps` entry has `event`, `message`, `type`, and `timestamp` keys.

    We poll the order-status endpoint until `steps` is non-empty (the
    workflow appends `"Processing order..."` before any activity runs, so
    this resolves quickly) or until a generous deadline expires. Polling
    on the same event loop as the worker lets the worker process
    workflow tasks between awaits.
    """
    test_client, _ = api_client

    checkout = await test_client.post("/api/checkout", json={"scenario": "happy"})
    assert checkout.status_code == 200, checkout.text
    order_id = checkout.json()["order_id"]

    body = None
    deadline = asyncio.get_event_loop().time() + 10.0
    while asyncio.get_event_loop().time() < deadline:
        response = await test_client.get(f"/api/order-status/{order_id}")
        assert response.status_code == 200, (
            f"expected 200, got {response.status_code}; body={response.text}"
        )
        body = response.json()
        if body["steps"] or body["status"] in ("completed", "failed"):
            break
        await asyncio.sleep(0.05)

    assert body is not None, "polling loop never executed"

    # Top-level shape (Req 4.2).
    for key in ("status", "current_step", "steps"):
        assert key in body, f"missing top-level key {key!r}; body={body}"
    assert isinstance(body["steps"], list), (
        f"`steps` is not a list: {type(body['steps']).__name__}"
    )
    assert body["steps"], (
        "steps list is empty after polling — workflow may not have run; "
        "cannot validate per-entry shape"
    )

    # Per-entry shape (Req 4.2): each Status_Step is a dict with the four
    # documented keys.
    expected_keys = {"event", "message", "type", "timestamp"}
    for idx, step in enumerate(body["steps"]):
        assert isinstance(step, dict), (
            f"step[{idx}] is not a dict: {type(step).__name__} ({step!r})"
        )
        missing = expected_keys - set(step.keys())
        assert not missing, (
            f"step[{idx}] missing keys {sorted(missing)}; got {sorted(step.keys())}"
        )


@pytest.mark.asyncio
async def test_get_order_status_unknown_id_returns_404(api_client):
    """GET /api/order-status/{order_id} returns HTTP 404 when no workflow
    exists for the given id.

    Validates: Requirement 4.4 — the Order_Status_API surfaces a missing
    workflow as a 404 with a descriptive error message rather than a 500
    or an opaque RPC error.

    The route handler catches `RPCError` with `status == NOT_FOUND` from
    `handle.query(...)` and re-raises it as `HTTPException(status_code=404)`.
    """
    test_client, _ = api_client

    response = await test_client.get("/api/order-status/order-does-not-exist")

    assert response.status_code == 404, (
        f"expected 404, got {response.status_code}; body={response.text}"
    )
    body = response.json()
    assert "detail" in body, f"missing 'detail' in response body: {body}"
    # Req 4.4: descriptive detail. The handler emits
    # `f"workflow {order_id} not found"`; assert on the substring so the
    # test is robust to message formatting tweaks.
    assert "not found" in body["detail"].lower(), (
        f"detail does not describe the missing workflow: {body['detail']!r}"
    )
