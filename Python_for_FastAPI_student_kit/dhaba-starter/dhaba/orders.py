"""Read the menu, place orders and change their status."""
import logging
from collections.abc import Iterator
from contextlib import contextmanager
from threading import Lock

from dhaba.database import connect
from dhaba.errors import BadOrder, LoginRequired
from dhaba.models import Dish, Order, User

logger = logging.getLogger(__name__)

# One database per CLI process. Never hold the lock or a connection over payment.
_payment_lock = Lock()
_paying: set[int] = set()


def get_menu() -> dict[str, Dish]:
    with connect() as db:
        rows = db.execute("SELECT name, price, cook_seconds FROM menu")
        return {row["name"]: Dish(**row) for row in rows}


def place_order(user: User, dish_name: str, quantity: int = 1) -> Order:
    menu = get_menu()
    if not isinstance(dish_name, str) or dish_name not in menu:
        raise BadOrder(f"We do not sell {dish_name}")
    if type(quantity) is not int or not 1 <= quantity <= 20:
        raise BadOrder("Quantity must be from 1 to 20")

    total = menu[dish_name].price * quantity
    with connect() as db:
        cursor = db.execute(
            "INSERT INTO orders (user_id, dish, quantity, total) VALUES (?, ?, ?, ?)",
            (user.id, dish_name, quantity, total),
        )
        order = Order(cursor.lastrowid, user.id, dish_name, quantity, total)
    logger.info("Order %d placed", order.id)
    return order


def orders_of(user: User) -> list[Order]:
    """Only this user's orders. Never show someone else's."""
    with connect() as db:
        rows = db.execute("SELECT * FROM orders WHERE user_id = ? ORDER BY id", (user.id,))
        return [Order(**row) for row in rows]


def orders_with_status(status: str) -> list[Order]:
    with connect() as db:
        rows = db.execute("SELECT * FROM orders WHERE status = ? ORDER BY id", (status,))
        return [Order(**row) for row in rows]


def cancel_order(user: User, order_id: int) -> None:
    """Cancel only the caller's placed order, before payment starts."""
    if user is None:
        raise LoginRequired()
    if type(order_id) is not int or not 1 <= order_id <= 2**63 - 1:
        raise BadOrder("Enter a positive order ID")

    rejected = "Order unavailable for cancellation. Only your unpaid orders can be cancelled."
    with _payment_lock:
        if order_id in _paying:
            raise BadOrder(rejected)
        with connect() as db:
            cursor = db.execute(
                "UPDATE orders SET status = 'cancelled' "
                "WHERE id = ? AND user_id = ? AND status = 'placed'",
                (order_id, user.id),
            )
            if cursor.rowcount != 1:
                raise BadOrder(rejected)
    logger.info("Order %d cancelled", order_id)


@contextmanager
def payment_claim(order: Order) -> Iterator[bool]:
    """Refresh a batch snapshot and reserve the order until payment is recorded."""
    with _payment_lock:
        with connect() as db:
            row = db.execute(
                "SELECT status FROM orders WHERE id = ? AND user_id = ?",
                (order.id, order.user_id),
            ).fetchone()
        if row is None:
            raise BadOrder("Order unavailable")
        order.status = row["status"]
        claimed = order.status == "placed" and order.id not in _paying
        if claimed:
            _paying.add(order.id)
    try:
        yield claimed
    finally:
        if claimed:
            with _payment_lock:
                _paying.remove(order.id)


def set_status(order: Order, status: str) -> None:
    if status == "cancelled":
        raise BadOrder("Use cancel_order to cancel an unpaid order")
    with connect() as db:
        cursor = db.execute(
            "UPDATE orders SET status = ? WHERE id = ? AND status != 'cancelled'",
            (status, order.id),
        )
        if cursor.rowcount != 1:
            raise BadOrder("Order unavailable for status changes")
    order.status = status
    logger.info("Order %d status changed to %s", order.id, status)


def all_orders() -> Iterator[Order]:
    """Give one order at a time, so a big table does not fill the memory."""
    with connect() as db:
        for row in db.execute("SELECT * FROM orders ORDER BY id"):
            yield Order(**row)
