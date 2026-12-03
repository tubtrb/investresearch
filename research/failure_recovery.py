"""Offline v0.3.0 frozen-support failure/recovery replay. No live signals or orders."""

import argparse
import json
from collections import deque
from dataclasses import asdict, dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path

ZERO = Decimal(0)
ONE = Decimal(1)
WINDOW = 20
RESEARCH_MODES = {"46_reentry": (46, True), "50_reentry": (50, True),
                  "54_no_reentry": (54, False)}


@dataclass(frozen=True)
class Session:
    """One exchange regular session. Missing observations use None, not omission."""
    day: date
    open: Decimal | None = None
    close: Decimal | None = None  # only a completed regular close
    eligible_open: bool = True


@dataclass(frozen=True)
class Fill:
    day: date
    kind: str
    shares: int
    price: Decimal
    net_cash: Decimal


@dataclass(frozen=True)
class Result:
    mode: str
    target_residual_pct: int
    target_residual_shares: int
    end_shares: int
    failure_confirmed: date | None
    reduction_open: date | None
    recovery_confirmed: date | None
    state: str
    cumulative_net_sales: Decimal
    maximum_reentry_cash: Decimal
    fills: tuple[Fill, ...]


def replay(sessions, *, support, episode_start, baseline_shares, current_shares,
           prior_verified_net_sales=ZERO, sell_cost_rate=ZERO, buy_cost_rate=ZERO,
           mode="46_reentry"):
    """Replay completed close signals and later supplied regular opens.

    Snapshot shares and verified cash are as of the start of the episode,
    before replaying any of its sessions. Supply pre-episode sessions to warm
    up the rolling SMA. Sessions must follow the venue calendar with placeholders
    for missing observations; never pass after-hours prices as regular prints.
    """
    pct, reentry = RESEARCH_MODES[mode]
    support, prior_verified_net_sales, sell_cost_rate, buy_cost_rate = map(
        Decimal, (support, prior_verified_net_sales, sell_cost_rate, buy_cost_rate))
    if not all(x.is_finite() for x in (support, prior_verified_net_sales,
                                       sell_cost_rate, buy_cost_rate)):
        raise ValueError("support, rates, and proceeds must be finite")
    if support <= ZERO or prior_verified_net_sales < ZERO:
        raise ValueError("use positive support and nonnegative verified proceeds")
    if not all(type(x) is int for x in (baseline_shares, current_shares)):
        raise ValueError("positions must be integer shares")
    if not 0 <= current_shares <= baseline_shares:
        raise ValueError("current position cannot exceed the frozen baseline")
    if prior_verified_net_sales and current_shares == baseline_shares:
        raise ValueError("prior sales need an already reduced current position")
    if not (ZERO <= sell_cost_rate < ONE and ZERO <= buy_cost_rate < ONE):
        raise ValueError("cost rates must be in [0, 1)")

    last_day = failure_day = trim_day = recovery_day = None
    first_trim_index = None
    down = up = 0
    target = baseline_shares * pct // 100
    held, net_sales = current_shares, prior_verified_net_sales
    fills = []
    closes = deque(maxlen=20)
    state = "watching_failure"

    for index, bar in enumerate(sessions):
        if last_day is not None and bar.day <= last_day:
            raise ValueError("sessions must be ordered and unique")
        last_day = bar.day
        for value in (bar.open, bar.close):
            if value is not None and (not value.is_finite() or value <= ZERO):
                raise ValueError("prices must be positive finite Decimal values")

        if bar.day >= episode_start:
            # Opens are processed before this session's close. A completed
            # signal can never execute at its own close or opening price.
            if state == "wait_reduction_open" and bar.eligible_open and bar.open is not None:
                trim_day, first_trim_index = bar.day, index
                sold = max(0, held - target)
                if sold:
                    net = sold * bar.open * (ONE - sell_cost_rate)
                    fills.append(Fill(bar.day, "reduce", sold, bar.open, net))
                    net_sales += net
                    held -= sold
                state = "watching_recovery" if reentry else "comparison_complete"

            if first_trim_index is not None:
                if state == "wait_reentry_open" and bar.eligible_open and bar.open is not None:
                    unit_cost = bar.open * (ONE + buy_cost_rate)
                    # Whole shares. Multiplying the unit denominator rather than
                    # rounding a percentage price leaves no deliberate overspend.
                    bought = int(net_sales // (2 * unit_cost))
                    if bought:
                        fills.append(Fill(bar.day, "reenter", bought, bar.open, -bought * unit_cost))
                        held += bought
                    state = "reentry_complete" if bought else "reentry_budget_insufficient"

        closes.append(bar.close)
        if bar.day < episode_start:
            continue

        if state == "watching_failure":
            down = down + 1 if bar.close is not None and bar.close < support else 0
            if down == 2:
                failure_day, state = bar.day, "wait_reduction_open"
        elif state in ("watching_recovery", "wait_reentry_open"):
            sma_available = len(closes) == 20 and None not in closes
            above = (sma_available and bar.close > support and
                     bar.close * 20 > sum(closes, ZERO))
            up = up + 1 if above else 0
            if state == "wait_reentry_open" and not above:
                recovery_day, state = None, "watching_recovery"
            elif state == "watching_recovery" and up == 2:
                recovery_day, state = bar.day, "wait_reentry_open"

        if first_trim_index is not None and index - first_trim_index == WINDOW - 1:
            if state in ("watching_recovery", "wait_reentry_open"):
                state = "research_window_complete"

    return Result(mode, pct, target, held, failure_day, trim_day, recovery_day,
                  state, net_sales, net_sales / 2 if reentry else ZERO, tuple(fills))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="JSON containing a snapshot and dated session rows")
    args = parser.parse_args()
    payload = json.loads(args.input.read_text(encoding="utf-8"), parse_float=Decimal)
    rows = payload.pop("sessions")
    payload["episode_start"] = date.fromisoformat(payload["episode_start"])
    records = (
        Session(date.fromisoformat(row["day"]),
                Decimal(str(row["open"])) if row.get("open") is not None else None,
                Decimal(str(row["close"])) if row.get("close") is not None else None,
                row.get("eligible_open", True))
        for row in rows
    )
    print(json.dumps(asdict(replay(records, **payload)), default=str, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
