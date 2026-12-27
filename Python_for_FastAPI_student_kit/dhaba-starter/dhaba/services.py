"""The outside world: a payment company and a weather API."""
import asyncio
import logging
import math
import random

import httpx2

from dhaba import config
from dhaba.decorators import retry
from dhaba.errors import PaymentFailed
from dhaba.models import Order

logger = logging.getLogger(__name__)
KARACHI = {"latitude": 24.86, "longitude": 67.01, "current": "precipitation"}


async def call_payment_company(order: Order) -> None:
    """A pretend payment company. Sometimes it is slow, sometimes it fails."""
    luck = random.random()
    await asyncio.sleep(5 if luck < 0.1 else 0.3)
    if luck > 0.8:
        raise ConnectionError("payment company did not answer")


@retry(times=3, on=PaymentFailed)
async def take_payment(order: Order) -> None:
    try:
        async with asyncio.timeout(config.PAYMENT_TIMEOUT):
            await call_payment_company(order)
    except (TimeoutError, ConnectionError) as error:
        raise PaymentFailed(order.id) from error


async def delivery_minutes(client: httpx2.AsyncClient) -> int:
    """30 minutes, or 50 when it rains. The weather must never stop us."""
    try:
        response = await client.get(config.WEATHER_URL, params=KARACHI)
        response.raise_for_status()
    except (httpx2.HTTPError, TimeoutError, ConnectionError) as error:
        logger.warning("Weather request failed (%s), using 30 minutes", type(error).__name__)
        return 30

    try:
        rain = response.json()["current"]["precipitation"]
    except (ValueError, KeyError, TypeError):
        logger.warning("Invalid weather response, using 30 minutes")
        return 30

    if type(rain) not in (int, float) or not 0 <= rain < math.inf:
        logger.warning("Invalid precipitation, using 30 minutes")
        return 30
    return 50 if rain > 0 else 30
