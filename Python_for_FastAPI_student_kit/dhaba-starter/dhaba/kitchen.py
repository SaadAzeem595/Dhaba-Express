"""Pay, cook and deliver many orders at the same time."""
import asyncio
import logging

import httpx2

from dhaba import config
from dhaba.decorators import async_timer
from dhaba.errors import PaymentFailed
from dhaba.models import Dish, Order
from dhaba.orders import get_menu, orders_with_status, payment_claim, set_status
from dhaba.services import delivery_minutes, take_payment

logger = logging.getLogger(__name__)
# Load the default trusted certificates once, outside the batch event loop.
_WEATHER_TLS = httpx2.create_ssl_context()


async def process_order(
    order: Order, dish: Dish, stoves: asyncio.Semaphore
) -> None:
    """Take one order from placed to delivered, or to failed."""
    with payment_claim(order) as claimed:
        if not claimed:
            return
        try:
            await take_payment(order)
        except PaymentFailed as error:
            set_status(order, "failed")
            logger.warning("%s", error)
            return
        set_status(order, "paid")

    async with stoves:
        await asyncio.sleep(dish.cook_seconds)
    set_status(order, "cooked")

    await asyncio.sleep(0.2)
    set_status(order, "delivered")


@async_timer
async def process_all() -> tuple[list[Order], int]:
    """Process every waiting order. Return the orders and delivery time."""
    waiting = orders_with_status("placed")
    menu = get_menu()
    stoves = asyncio.Semaphore(config.STOVES)

    async with httpx2.AsyncClient(timeout=5, verify=_WEATHER_TLS) as client:
        async with asyncio.TaskGroup() as group:
            minutes = group.create_task(delivery_minutes(client))
            for order in waiting:
                group.create_task(process_order(order, menu[order.dish], stoves))

    return waiting, minutes.result()
