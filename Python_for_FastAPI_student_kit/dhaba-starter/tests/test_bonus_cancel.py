"""Bonus 1: unpaid order cancellation, including both sides of the payment race."""
import asyncio
import json
import sqlite3
from dataclasses import replace
from unittest.mock import AsyncMock

import pytest

from dhaba import app, database, kitchen, orders, report, services
from dhaba.errors import BadOrder, LoginRequired
from dhaba.models import User


@pytest.fixture
def customer():
    with database.connect() as db:
        db.executemany("INSERT INTO users VALUES (?, ?, 'unused')", [(1, "a"), (2, "b")])
    return User(1, "a")


@pytest.fixture
def session(customer):
    current = app.Session()
    current.user = customer
    return current


def test_cancel_retains_record_and_closes_connection(customer, monkeypatch):
    item = orders.place_order(customer, "chai", 3)
    other = orders.place_order(customer, "naan")
    opened = []
    connect = sqlite3.connect

    def track(path):
        db = connect(path)
        opened.append(db)
        return db

    monkeypatch.setattr(sqlite3, "connect", track)
    orders.cancel_order(customer, item.id)
    with pytest.raises(sqlite3.ProgrammingError, match="closed"):
        opened[0].execute("SELECT 1")
    database.create_tables()
    assert orders.orders_of(customer) == [replace(item, status="cancelled"), other]
    with database.connect() as db:
        assert db.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert not db.execute("PRAGMA foreign_key_check").fetchall()


def test_authentication_required(customer):
    item = orders.place_order(customer, "chai")
    assert "log in" in asyncio.run(app.handle(app.Session(), f"cancel {item.id}"))
    with pytest.raises(LoginRequired):
        orders.cancel_order(None, item.id)
    assert orders.orders_of(customer) == [item]


def test_foreign_and_missing_indistinguishable(session):
    other = User(2, "b")
    item = orders.place_order(other, "chai")
    foreign = asyncio.run(app.handle(session, f"cancel {item.id}"))
    assert foreign.startswith("Sorry") and foreign == asyncio.run(app.handle(session, "cancel 999"))
    assert orders.orders_of(other) == [item]


@pytest.mark.parametrize("state", ["paid", "cooked", "delivered", "failed", "cancelled"])
def test_rejected_status(customer, state):
    item = orders.place_order(customer, "chai")
    if state == "cancelled":
        orders.cancel_order(customer, item.id)
    else:
        orders.set_status(item, state)
    with pytest.raises(BadOrder):
        orders.cancel_order(customer, item.id)
    assert orders.orders_of(customer) == [replace(item, status=state)]


def test_cli_and_history(session):
    item = orders.place_order(session.user, "chai")
    identity = session.user
    assert "cancel" in asyncio.run(app.handle(session, "help"))
    assert "cancelled" in asyncio.run(app.handle(session, f"cancel {item.id}"))
    assert session.user is identity
    assert "cancelled" in asyncio.run(app.handle(session, "my-orders"))


@pytest.mark.parametrize("value", ["", "abc", "-1", "0", "1.1", "1 2", "1'--",
                                  "\u00b2", str(2**63), "9" * 5000], ids=[
    "missing", "text", "negative", "zero", "fraction", "extra", "sql-like",
    "superscript", "overflow", "huge",
])
def test_invalid_cli_id(session, value):
    item = orders.place_order(session.user, "chai")
    response = asyncio.run(app.handle(session, "cancel " + value))
    assert response.startswith(("Sorry:", "Please check"))
    assert orders.orders_of(session.user) == [item]


def test_decimal_unicode_id(session):
    item = orders.place_order(session.user, "chai")
    assert item.id == 1
    assert "cancelled" in asyncio.run(app.handle(session, "cancel \u0661"))


def test_stale_order_cannot_be_revived(customer, monkeypatch):
    stale = orders.place_order(customer, "chai")
    orders.cancel_order(customer, stale.id)
    payment = AsyncMock()
    monkeypatch.setattr(kitchen, "take_payment", payment)
    asyncio.run(kitchen.process_order(stale, orders.get_menu()["chai"], asyncio.Semaphore(1)))
    payment.assert_not_awaited()
    assert stale.status == "cancelled"
    with pytest.raises(BadOrder):
        orders.set_status(stale, "placed")
    assert orders.orders_of(customer) == [stale]


@pytest.mark.parametrize("interrupt", [True, False])
def test_payment_boundary(session, monkeypatch, interrupt):
    item = orders.place_order(session.user, "chai")
    dish = replace(orders.get_menu()["chai"], cook_seconds=0)

    async def run():
        started, release = asyncio.Event(), asyncio.Event()

        async def pay(order):
            started.set()
            await release.wait()

        monkeypatch.setattr(services, "call_payment_company", pay)
        task = asyncio.create_task(kitchen.process_order(item, dish, asyncio.Semaphore(1)))
        await asyncio.wait_for(started.wait(), 3)
        assert (await app.handle(session, f"cancel {item.id}")).startswith("Sorry:")
        assert orders.orders_of(session.user)[0].status == "placed"
        if interrupt:
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
            orders.cancel_order(session.user, item.id)
        else:
            release.set()
            await task
            with pytest.raises(BadOrder):
                orders.cancel_order(session.user, item.id)

    asyncio.run(run())
    assert orders.orders_of(session.user)[0].status == ("cancelled" if interrupt else "delivered")


def test_batch_and_report(customer, monkeypatch, tmp_path):
    cancelled = orders.place_order(customer, "karahi", 10)
    live = orders.place_order(customer, "chai", 2)
    orders.cancel_order(customer, cancelled.id)
    pay = AsyncMock()
    monkeypatch.setattr(services, "call_payment_company", pay)
    monkeypatch.setattr(kitchen, "delivery_minutes", AsyncMock(return_value=30))
    done, minutes = asyncio.run(kitchen.process_all())
    assert done == [replace(live, status="delivered")] and minutes == 30
    pay.assert_awaited_once_with(done[0])
    summary = report.build_report(orders.all_orders())
    assert summary == {"orders": 2, "by_status": {"cancelled": 1, "delivered": 1},
                       "revenue": 160, "best_seller": "chai"}
    path = tmp_path / "report.json"
    report.save_report(summary, str(path))
    assert json.loads(path.read_text(encoding="utf-8")) == summary
