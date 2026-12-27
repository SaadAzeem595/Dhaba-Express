"""Three decorators that the rest of the program uses."""
import asyncio
import logging
import time
from functools import wraps

logger = logging.getLogger(__name__)

COMMANDS: dict = {}


def command(name: str):
    """Save a function under a command name, like @app.get saves a path."""
    def decorator(func):
        COMMANDS[name] = func
        return func

    return decorator


def async_timer(func):
    """Log how long an async function takes."""
    @wraps(func)
    async def wrapper(*args, **kwargs):
        start = time.perf_counter()
        try:
            return await func(*args, **kwargs)
        finally:
            logger.info("%s took %.6fs", func.__name__, time.perf_counter() - start)

    return wrapper


def retry(times: int, on: type[Exception]):
    """Run an async function again if it fails with the given error."""
    if times < 1:
        raise ValueError("times must be at least 1")

    def decorator(func):
        @wraps(func)
        async def wrapper(*args, **kwargs):
            for attempt in range(1, times + 1):
                try:
                    return await func(*args, **kwargs)
                except asyncio.CancelledError:
                    raise
                except on:
                    logger.warning("%s failed on attempt %d/%d", func.__name__, attempt, times)
                    if attempt == times:
                        raise

        return wrapper

    return decorator
