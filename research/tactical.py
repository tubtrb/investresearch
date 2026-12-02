"""Research-only tactical review with point-in-time, same-scope evidence."""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal, InvalidOperation

RULE_VERSION = "0.2.0"


def number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return None
    try:
        result = Decimal(str(value))
    except InvalidOperation:
        return None
    return result if result.is_finite() else None


def timestamp(value):
    try:
        point = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return point if point.tzinfo is not None else None
    except (AttributeError, ValueError):
        return None


def trading_day(value):
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        return None


def all_known(*values):
    if any(value is False for value in values):
        return False
    return True if all(value is True for value in values) else None


def usable(row, cutoff):
    available = timestamp(row.get("available_at"))
    return bool(available and cutoff and available <= cutoff
                and isinstance(row.get("source"), str) and row["source"].strip())


def final_stock_flow(pair, symbol, day, cutoff, regular_close):
    current, prior = pair.get("current", {}), pair.get("reference", {})
    if not all(isinstance(row, dict) and usable(row, cutoff) for row in (current, prior)):
        return None
    if not all(row.get("venue") == "KRX" and row.get("session") == "regular"
               and row.get("scope") == "stock_foreign_cash"
               and row.get("status") == "final" and row.get("symbol") == symbol
               and row.get("unit") in {"shares", "krw"} for row in (current, prior)):
        return None
    if any(current.get(key) != prior.get(key) for key in ("unit", "source", "window")):
        return None
    old_day = trading_day(prior.get("day"))
    if (current.get("window") != "session_total" or trading_day(current.get("day")) != day
            or not old_day or not day or old_day >= day
            or timestamp(prior["available_at"]) >= timestamp(current["available_at"])):
        return None
    now, before = number(current.get("net")), number(prior.get("net"))
    if now is None or before is None:
        return None
    if now >= before:
        return False
    if now < 0:
        return True
    material_pct = number(pair.get("minimum_positive_drop_pct"))
    threshold_known = timestamp(pair.get("threshold_known_at"))
    if (before <= 0 or material_pct is None or not (0 < material_pct <= 100)
            or not threshold_known or threshold_known >= regular_close):
        return None
    return (before - now) * 100 >= before * material_pct


def evaluate(ticket, cutoff, regular_close):
    """Return one review state. No account inputs are stored by this module."""
    cutoff = timestamp(cutoff) if isinstance(cutoff, str) else cutoff
    regular_close = timestamp(regular_close)
    day = trading_day(ticket.get("day"))
    symbol = ticket.get("symbol")
    stock, index = ticket.get("stock", {}), ticket.get("index", {})
    levels = ticket.get("levels", {})
    downside, reclaim, low, high, floor = (
        number(levels.get(key)) for key in
        ("support", "reclaim", "resistance_low", "resistance_high", "minimum_exit")
    )
    valid_levels = all(v is not None and v > 0 for v in (downside, reclaim, low, high, floor))
    level_time = timestamp(levels.get("known_at"))
    valid_levels = bool(valid_levels and floor <= downside < reclaim < low <= high
                        and level_time and regular_close and level_time < regular_close)

    def final_bar(row, target):
        observed = timestamp(row.get("available_at"))
        return (bool(day and target and regular_close and cutoff
                     and regular_close.date() == day
                     and regular_close <= cutoff and observed and observed >= regular_close
                     and row.get("symbol") == target)
                and trading_day(row.get("day")) == day
                and row.get("venue") == "KRX" and row.get("session") == "regular"
                and row.get("status") == "final" and usable(row, cutoff))

    close, bar_high = number(stock.get("close")), number(stock.get("high"))
    valid_price = bool(final_bar(stock, symbol) and close is not None
                       and bar_high is not None and 0 < close <= bar_high)
    index_close, index_open = number(index.get("close")), number(index.get("open"))
    index_rejected = None
    if (final_bar(index, "KOSPI") and index_close is not None and index_open is not None
            and min(index_close, index_open) > 0):
        index_rejected = index_close < index_open
    flows = ticket.get("foreign_flow", {})
    current_flow = timestamp(flows.get("current", {}).get("available_at"))
    flow_weaker = (final_stock_flow(flows, symbol, day, cutoff, regular_close)
                   if regular_close and current_flow and current_flow >= regular_close else None)

    cost = ticket.get("cost", {})
    basis, sell_pct = number(cost.get("basis")), number(cost.get("sell_cost_pct"))
    cost_allows = None
    if (valid_price and valid_levels and basis is not None and sell_pct is not None
            and basis > 0 and 0 <= sell_pct < 100):
        cost_allows = close >= floor and close * (1 - sell_pct / 100) > basis

    below_support = close < downside if valid_price and valid_levels else None
    failed_reclaim = close < reclaim if valid_price and valid_levels else None
    resistance_rejected = (bar_high >= low and close < low
                           if valid_price and valid_levels else None)
    defensive = all_known(below_support, failed_reclaim, flow_weaker, cost_allows)
    profit = all_known(resistance_rejected, index_rejected, flow_weaker, cost_allows)
    status = "review_defense" if defensive is True else (
        "review_profit" if profit is True else "hold")
    return {
        "rule_version": RULE_VERSION, "mode": "research_only", "status": status,
        "review_units": {"hold": 0, "review_profit": 2, "review_defense": 3}[status],
        "conditions": {
            "below_support": below_support,
            "failed_reclaim": failed_reclaim,
            "resistance_rejected": resistance_rejected,
            "index_rejected": index_rejected,
            "foreign_flow_weaker": flow_weaker,
            "cost_allows_review": cost_allows,
            "defense": defensive,
            "profit": profit,
        },
        "sources": {
            key: {"source": row["source"], "available_at": row["available_at"]}
            for key, row in (
                ("stock", stock), ("index", index),
                ("flow_current", flows.get("current", {})),
                ("flow_reference", flows.get("reference", {})),
            ) if isinstance(row, dict) and usable(row, cutoff)
        },
    }


def check_entry_window(sessions, first_confirmation, entry_end):
    """A confirmed signal must precede a listed session inside the entry window."""
    days = [trading_day(value) for value in sessions]
    first, end = trading_day(first_confirmation), trading_day(entry_end)
    if (not first or not end or not days or any(day is None for day in days)
            or days != sorted(set(days)) or first not in days or end not in days):
        return {"status": "unknown", "first_entry": None}
    next_index = days.index(first) + 1
    if next_index >= len(days):
        return {"status": "blocked", "first_entry": None}
    earliest = days[next_index]
    return {"status": "feasible" if earliest <= end else "blocked",
            "first_entry": earliest.isoformat()}
