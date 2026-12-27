"""The screen: read a command, run it, show the answer."""
import asyncio
import inspect
import logging
import signal
import sqlite3
from collections.abc import Callable
from getpass import getpass
from threading import current_thread, main_thread

from dhaba import accounts, orders
from dhaba.database import create_tables
from dhaba.decorators import COMMANDS, command
from dhaba.errors import BadOrder, ConfigurationError, DhabaError, LoginRequired
from dhaba.kitchen import process_all
from dhaba.logs import setup_logging
from dhaba.models import User
from dhaba.report import build_report, save_report

logger = logging.getLogger(__name__)


class Session:
    """Remembers who is logged in."""

    def __init__(self):
        self.user: User | None = None

    def require_user(self) -> User:
        if self.user is None:
            raise LoginRequired()
        return self.user


def _prompt(reader: Callable[[str], str], prompt: str) -> str:
    # Only prompt between operations. A cancelled executor cannot stop a blocked read.
    if current_thread() is not main_thread():
        return reader(prompt)
    previous = signal.signal(signal.SIGINT, signal.default_int_handler)
    try:
        return reader(prompt)
    finally:
        signal.signal(signal.SIGINT, previous)


@command("register")
async def register(session: Session, username: str) -> str:
    password = _prompt(getpass, "Password: ")
    # Hashing is slow on purpose, so run it in a thread
    session.user = await asyncio.to_thread(accounts.register, username, password)
    return f"Welcome, {username}!"


@command("login")
async def login(session: Session, username: str) -> str:
    password = _prompt(getpass, "Password: ")
    session.user = await asyncio.to_thread(accounts.login, username, password)
    return f"Welcome back, {username}!"


@command("logout")
async def logout(session: Session) -> str:
    session.user = None
    return "Logged out."


@command("menu")
async def menu(session: Session) -> str:
    dishes = orders.get_menu().values()
    return "\n".join(f"{d.name:<10} Rs {d.price}" for d in dishes)


@command("order")
async def order(session: Session, dish: str, quantity: str = "1") -> str:
    user = session.require_user()
    if not quantity.isdecimal():
        raise BadOrder("Invalid quantity")
    try:
        count = int(quantity)
    except ValueError as error:
        raise BadOrder("Invalid quantity") from error
    item = orders.place_order(user, dish, count)
    return f"Order #{item.id} placed: {item.quantity} x {item.dish}, Rs {item.total}"


@command("cancel")
async def cancel(session: Session, order_id: str) -> str:
    user = session.require_user()
    if not order_id.isdecimal() or len(order_id) > 19:
        raise BadOrder("Enter a positive order ID")
    number = int(order_id)
    orders.cancel_order(user, number)
    return f"Order #{number} cancelled"


@command("my-orders")
async def my_orders(session: Session) -> str:
    history = orders.orders_of(session.require_user())
    return "\n".join(
        f"#{item.id}: {item.quantity} x {item.dish}, Rs {item.total} ({item.status})"
        for item in history
    ) or "No orders yet."


@command("cook")
async def cook(session: Session) -> str:
    session.require_user()
    processed, minutes = await process_all()
    lines = [f"Order #{item.id}: {item.status}" for item in processed]
    if not lines:
        lines.append("No orders waiting.")
    lines.append(f"Estimated delivery: {minutes} minutes")
    return "\n".join(lines)


@command("report")
async def report(session: Session) -> str:
    session.require_user()
    summary = build_report(orders.all_orders())
    try:
        save_report(summary)
    except OSError as error:
        raise DhabaError("Could not write report.json. Check directory permissions.") from error
    counts = ", ".join(f"{status}: {count}" for status, count in summary["by_status"].items())
    return (
        f"Orders: {summary['orders']}\n"
        f"By status: {counts or 'none'}\n"
        f"Revenue: Rs {summary['revenue']}\n"
        f"Best seller: {summary['best_seller'] or 'none'}\n"
        "Saved to report.json"
    )


async def handle(session: Session, line: str) -> str:
    """Find the command, run it and turn errors into friendly messages."""
    if not line.strip():
        return ""
    name, *args = line.split()
    if name not in COMMANDS:
        return "Commands: " + ", ".join(COMMANDS) + ", quit"
    handler = COMMANDS[name]
    try:
        inspect.signature(handler).bind(session, *args)
    except TypeError:
        return f"Please check what you typed after {name}"
    try:
        result = handler(session, *args)
        return await result if inspect.isawaitable(result) else result
    except DhabaError as error:
        return f"Sorry: {error}"
    except EOFError:
        raise
    except Exception:
        logger.exception("Unexpected error in %s", name)
        return "Something went wrong. The details are in the log file."


async def run() -> None:
    try:
        setup_logging()
    except OSError as error:
        raise ConfigurationError("Cannot open LOG_FILE for writing") from error
    try:
        create_tables()
    except sqlite3.OperationalError as error:
        raise ConfigurationError(f"Cannot initialize DB_PATH: {error}") from error
    session = Session()
    print("Dhaba Express. Type help to see the commands.")
    while True:
        try:
            line = _prompt(input, "> ").strip()
            if line == "quit":
                break
            if line:
                print(await handle(session, line))
        except EOFError:
            break
