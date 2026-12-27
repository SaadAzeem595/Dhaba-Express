import asyncio

from dhaba.errors import ConfigurationError

try:
    from dhaba.app import run
except ConfigurationError as error:
    if __name__ != "__main__":
        raise
    raise SystemExit(f"Configuration error: {error}") from None

if __name__ == "__main__":
    try:
        asyncio.run(run())
    except ConfigurationError as error:
        raise SystemExit(f"Configuration error: {error}") from None
    except KeyboardInterrupt:
        print()
