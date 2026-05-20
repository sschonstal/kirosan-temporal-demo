"""Temporal worker entrypoint. Run with: python -m fulfillment.worker"""

import asyncio
import logging
import sys

from temporalio.client import Client
from temporalio.worker import Worker

from fulfillment.constants import TASK_QUEUE, TEMPORAL_TARGET
from fulfillment.workflows import OrderFulfillmentWorkflow
from fulfillment.activities import (
    check_and_reserve_inventory,
    charge_payment,
    ship_product,
    refund_payment,
    restock_inventory,
)


async def main() -> None:
    try:
        client = await Client.connect(TEMPORAL_TARGET)
    except Exception as exc:
        logging.error("Cannot reach Temporal dev server: %s", exc)
        sys.exit(1)

    worker = Worker(
        client,
        task_queue=TASK_QUEUE,
        workflows=[OrderFulfillmentWorkflow],
        activities=[
            check_and_reserve_inventory,
            charge_payment,
            ship_product,
            refund_payment,
            restock_inventory,
        ],
    )
    await worker.run()


if __name__ == "__main__":
    asyncio.run(main())
