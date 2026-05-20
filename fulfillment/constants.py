"""Shared Temporal constants."""

from enum import StrEnum

TASK_QUEUE = "order-fulfillment"
TEMPORAL_TARGET = "localhost:7233"


class Scenario(StrEnum):
    HAPPY = "happy"
    SHIPPING_FAILURE = "shipping_failure"
    CARD_DECLINED = "card_declined"
