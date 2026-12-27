"""Turn all orders into one summary."""
import json
from collections import Counter
from collections.abc import Iterable

from dhaba.models import Order


def build_report(orders: Iterable[Order]) -> dict:
    """Summarize one pass over orders. Ties favor the first delivered dish seen."""
    statuses = Counter()
    sold = Counter()
    revenue = 0
    for order in orders:
        statuses[order.status] += 1
        if order.status == "delivered":
            revenue += order.total
            sold[order.dish] += order.quantity
    return {
        "orders": statuses.total(),
        "by_status": dict(statuses),
        "revenue": revenue,
        "best_seller": sold.most_common(1)[0][0] if sold else None,
    }


def save_report(report: dict, path: str = "report.json") -> None:
    with open(path, "w", encoding="utf-8") as output:
        json.dump(report, output, ensure_ascii=False, indent=2)
        output.write("\n")
