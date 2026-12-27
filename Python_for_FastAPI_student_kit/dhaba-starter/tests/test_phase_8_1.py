"""Phase 8.1 regression tests. The original milestone suites remain independent."""
import asyncio
import os
import runpy
import sqlite3
from pathlib import Path
from unittest.mock import patch

import pytest

from dhaba import accounts, app, config, database, kitchen, orders, services
from dhaba.errors import ConfigurationError

MAIN = Path(app.__file__).resolve().parents[1] / "main.py"


def test_relationships_and_rollback():
    user = accounts.register("customer", "fixture-only")
    valid = orders.place_order(user, "chai")
    for owner, dish in [(user.id + 1, "chai"), (user.id, "missing")]:
        with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
            with database.connect() as db:
                assert db.execute("PRAGMA foreign_keys").fetchone()[0] == 1
                db.execute("UPDATE orders SET status = 'paid'")
                db.execute(
                    "INSERT INTO orders(user_id, dish, quantity, total) VALUES (?, ?, 1, 80)",
                    (owner, dish),
                )
        with pytest.raises(sqlite3.ProgrammingError, match="closed"):
            db.execute("SELECT 1")
    database.create_tables()
    assert list(orders.all_orders()) == [valid]
    with database.connect() as db:
        assert not db.execute("PRAGMA foreign_key_check").fetchall()


def read_settings(**values):
    with patch.dict(os.environ, values, clear=True), patch("dotenv.load_dotenv"):
        return runpy.run_path(config.__file__)


def test_defaults_and_overrides():
    settings = read_settings()
    assert settings["STOVES"] == settings["PAYMENT_TIMEOUT"] == 2
    assert settings["DB_PATH"] == "dhaba.db"
    assert settings["LOG_FILE"] == "dhaba.log"
    assert settings["WEATHER_URL"] == "https://api.open-meteo.com/v1/forecast"
    settings = read_settings(STOVES="3", PAYMENT_TIMEOUT="0.5")
    assert settings["STOVES"] == 3 and settings["PAYMENT_TIMEOUT"] == 0.5


@pytest.mark.parametrize("name,value", [
    ("STOVES", "0"), ("STOVES", "-1"), ("STOVES", "abc"),
    ("PAYMENT_TIMEOUT", "0"), ("PAYMENT_TIMEOUT", "-1"), ("PAYMENT_TIMEOUT", "abc"),
    ("PAYMENT_TIMEOUT", "nan"), ("PAYMENT_TIMEOUT", "inf"),
    ("WEATHER_URL", "invalid"), ("WEATHER_URL", "https://example.org:65536"),
    ("DB_PATH", ""), ("LOG_FILE", "."),
])
def test_invalid_settings(name, value):
    with pytest.raises(ConfigurationError, match=name):
        read_settings(**{name: value})


@pytest.mark.parametrize("inputs", [["quit"], [EOFError], [KeyboardInterrupt], ["login x", EOFError]])
def test_terminal_exit(inputs, monkeypatch):
    monkeypatch.setattr(app, "setup_logging", lambda: None)
    with patch("builtins.input", side_effect=inputs), patch.object(app, "getpass", side_effect=EOFError):
        runpy.run_path(str(MAIN), run_name="__main__")


@pytest.mark.parametrize("stage,expected", [("payment", "placed"), ("cooking", "paid")])
def test_cancel_batch(stage, expected, monkeypatch):
    user = accounts.register("customer", "fixture-only")
    orders.place_order(user, "chai")
    clients = []
    permits = []
    client_type = kitchen.httpx2.AsyncClient
    semaphore = asyncio.Semaphore

    def client(**kwargs):
        clients.append(client_type(**kwargs))
        return clients[-1]

    def stoves(count):
        permits.append(semaphore(count))
        return permits[-1]

    async def verify():
        started = asyncio.Event()

        async def pause(_):
            started.set()
            await asyncio.Event().wait()

        async def success(_):
            return None

        async def weather(_):
            return 30

        monkeypatch.setattr(kitchen.httpx2, "AsyncClient", client)
        monkeypatch.setattr(kitchen, "delivery_minutes", weather)
        monkeypatch.setattr(asyncio, "Semaphore", stoves)
        monkeypatch.setattr(services, "call_payment_company", pause if stage == "payment" else success)
        if stage == "cooking":
            monkeypatch.setattr(asyncio, "sleep", pause)
        before = asyncio.all_tasks()
        task = asyncio.create_task(kitchen.process_all())
        await asyncio.wait_for(started.wait(), 5)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert asyncio.all_tasks() == before
        assert len(clients) == 1 and clients[0].is_closed
        assert len(permits) == 1
        async with asyncio.timeout(1):
            for _ in range(config.STOVES):
                await permits[0].acquire()
            for _ in range(config.STOVES):
                permits[0].release()

    asyncio.run(verify())
    assert orders.orders_of(user)[0].status == expected
