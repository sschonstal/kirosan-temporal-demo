"""In-process mock services for inventory, payment, and shipping."""

import uuid


class _InventoryService:
    def __init__(self) -> None:
        self._stock: dict[str, int] = {}
        self._reservations: dict[str, list[dict]] = {}

    def reserve(self, items: list[dict]) -> str:
        for item in items:
            product_id = item["product_id"]
            if product_id not in self._stock:
                self._stock[product_id] = 10
            self._stock[product_id] -= item["quantity"]
        reservation_id = str(uuid.uuid4())
        self._reservations[reservation_id] = list(items)
        return reservation_id

    def restock(self, reservation_id: str, items: list[dict]) -> None:
        for item in items:
            product_id = item["product_id"]
            self._stock[product_id] = self._stock.get(product_id, 0) + item["quantity"]
        self._reservations.pop(reservation_id, None)


class _PaymentService:
    """Charges and refunds are deduplicated by idempotency_key to tolerate activity retries."""

    def __init__(self) -> None:
        self._charges: dict[str, str] = {}
        self._refunds: dict[str, str] = {}

    def charge(self, amount: float, idempotency_key: str) -> str:
        if idempotency_key in self._charges:
            return self._charges[idempotency_key]
        transaction_id = f"txn-{uuid.uuid4()}"
        self._charges[idempotency_key] = transaction_id
        return transaction_id

    def refund(self, transaction_id: str, idempotency_key: str) -> str:
        if idempotency_key in self._refunds:
            return self._refunds[idempotency_key]
        refund_id = f"refund-{uuid.uuid4()}"
        self._refunds[idempotency_key] = refund_id
        return refund_id


class _ShippingService:
    def ship(self, order_id: str) -> str:
        return f"track-{uuid.uuid4()}"


inventory_service = _InventoryService()
payment_service = _PaymentService()
shipping_service = _ShippingService()
