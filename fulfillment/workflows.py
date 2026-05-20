"""Order fulfillment workflow: reserve → charge → ship → sleep, with saga compensation."""

from datetime import timedelta

from temporalio import workflow
from temporalio.common import RetryPolicy
from temporalio.exceptions import ActivityError

from fulfillment.constants import Scenario

with workflow.unsafe.imports_passed_through():
    from fulfillment.activities import (
        check_and_reserve_inventory,
        charge_payment,
        ship_product,
        refund_payment,
        restock_inventory,
    )


DEFAULT_RETRY = RetryPolicy(
    maximum_attempts=3,
    initial_interval=timedelta(seconds=2),
    backoff_coefficient=2.0,
)

PAYMENT_RETRY = RetryPolicy(
    maximum_attempts=3,
    initial_interval=timedelta(seconds=2),
    backoff_coefficient=2.0,
    non_retryable_error_types=["CardDeclinedException"],
)

CART_ITEMS = [
    {"product_id": "quantum_core", "name": "QuantumCore Processor", "price": 299.99, "quantity": 1},
    {"product_id": "neural_sync",  "name": "NeuralSync Hub",        "price": 199.99, "quantity": 1},
    {"product_id": "photon_beam",  "name": "PhotonBeam Transmitter","price": 249.99, "quantity": 1},
]
CART_TOTAL = 749.97


@workflow.defn
class OrderFulfillmentWorkflow:

    def __init__(self) -> None:
        self.status_steps: list[dict] = []
        self.status: str = "running"
        self.current_step: str = ""
        self.compensations: list[tuple[str, dict]] = []

    @workflow.run
    async def run(self, scenario: Scenario) -> None:
        self._append_status("processing", "Processing order...", "success")
        try:
            self.current_step = "reserving_inventory"
            reservation_id = await workflow.execute_activity(
                check_and_reserve_inventory,
                CART_ITEMS,
                start_to_close_timeout=timedelta(seconds=10),
                schedule_to_close_timeout=timedelta(seconds=30),
                retry_policy=DEFAULT_RETRY,
            )
            self.compensations.append(
                ("restock", {"reservation_id": reservation_id, "items": CART_ITEMS})
            )
            self._append_status("inventory_reserved", "✓ Inventory reserved", "success")

            self.current_step = "charging_payment"
            transaction_id = await workflow.execute_activity(
                charge_payment,
                args=[CART_TOTAL, scenario],
                start_to_close_timeout=timedelta(seconds=10),
                schedule_to_close_timeout=timedelta(seconds=30),
                retry_policy=PAYMENT_RETRY,
            )
            self.compensations.append(("refund", {"transaction_id": transaction_id}))
            self._append_status("payment_charged", "✓ Payment charged $749.97", "success")

            self.current_step = "shipping_product"
            self._append_status("shipping_product", "Shipping product...", "warning")
            await workflow.execute_activity(
                ship_product,
                args=[workflow.info().workflow_id, scenario],
                start_to_close_timeout=timedelta(seconds=10),
                schedule_to_close_timeout=timedelta(seconds=60),
                heartbeat_timeout=timedelta(seconds=3),
                retry_policy=DEFAULT_RETRY,
            )
            self._append_status("order_placed", "✓ Order placed!", "success")

            await workflow.sleep(30)
            self._append_status("package_shipped", "✓ Package shipped!", "success")
            self.status = "completed"

        except ActivityError as exc:
            if self.current_step == "shipping_product":
                self._append_status(
                    "shipping_exhausted",
                    "✗ Shipping failed after 3 attempts — rolling back",
                    "error",
                )
            message = exc.cause.message if exc.cause else str(exc)
            self._append_status("failed", f"Order failed: {message}", "error")
            await self._compensate()
            self.status = "failed"

    async def _compensate(self) -> None:
        for action, kwargs in reversed(self.compensations):
            try:
                if action == "refund":
                    await workflow.execute_activity(
                        refund_payment,
                        kwargs["transaction_id"],
                        start_to_close_timeout=timedelta(seconds=10),
                        schedule_to_close_timeout=timedelta(seconds=30),
                        retry_policy=DEFAULT_RETRY,
                    )
                    self._append_status("refunded", "↩ Payment refunded", "warning")
                elif action == "restock":
                    await workflow.execute_activity(
                        restock_inventory,
                        args=[kwargs["reservation_id"], kwargs["items"]],
                        start_to_close_timeout=timedelta(seconds=10),
                        schedule_to_close_timeout=timedelta(seconds=30),
                        retry_policy=DEFAULT_RETRY,
                    )
                    self._append_status("restocked", "↩ Inventory restocked", "warning")
            except ActivityError as comp_exc:
                self._append_status(
                    "compensation_failed",
                    f"Compensation {action} failed: {comp_exc}",
                    "error",
                )

    def _append_status(self, event: str, message: str, type_: str) -> None:
        self.status_steps.append({
            "event": event,
            "message": message,
            "type": type_,
            "timestamp": workflow.now().isoformat(),
        })

    @workflow.query
    def get_order_status(self) -> dict:
        return {
            "status": self.status,
            "current_step": self.current_step,
            "steps": list(self.status_steps),
        }
