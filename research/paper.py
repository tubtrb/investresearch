"""Paper ledger after explicitly registered signals; no discovery or orders."""
from decimal import Decimal, ROUND_FLOOR
from datetime import date


def _dec(value):
    n=Decimal(str(value))
    if not n.is_finite() or n<=0:
        raise ValueError("Expected a positive finite value")
    return n


def replay(sessions, bars, ticket, cutoff, capital=100_000_000, fee="0.0015"):
    # One A or B alternative per call. A registration must give signal times and
    # a next-open executable band, not a hypothetical fill on the signal close.
    days=[date.fromisoformat(s) for s in sessions]
    if not days or days!=sorted(set(days)):
        raise ValueError("Unique ordered regular sessions required")
    cut=date.fromisoformat(cutoff)
    first,last=map(date.fromisoformat,(ticket["entry_start"],ticket["entry_end"]))
    fixed=date.fromisoformat(ticket["final_open"])
    time_stop=ticket.get("max_holding_sessions")
    if time_stop is not None and (type(time_stop) is not int or time_stop<1):
        raise ValueError("Invalid holding limit")
    if not first<=last<fixed or fixed not in days:
        raise ValueError("Entry window and fixed final open must be registered")
    cost=Decimal(fee)
    cash=_dec(capital)
    if not cost.is_finite() or not 0<=cost<1:
        raise ValueError("Invalid fee")
    qty=0; entry=None; entry_day=None
    state="awaiting_signal"
    for i,day in enumerate(days):
        if day>cut or day<first or day>fixed:
            continue
        ds=day.isoformat()
        row=bars.get(ds)
        if not qty:
            if day>last:
                state="unfilled"; break
            si=i-1
            if si<0:
                continue
            prior=days[si].isoformat()
            allowed=ticket.get("prior_close_signals",{}).get(prior)
            if allowed is None:
                continue
            lo,hi=map(_dec,allowed)
            if lo>hi:
                raise ValueError("Invalid open band")
            if not row or row.get("open") is None:
                state="data_missing";break
            op=_dec(row["open"])
            if not lo<=op<=hi:
                state="open_outside_band";continue
            qty=int((cash/(op*(1+cost))).to_integral_value(rounding=ROUND_FLOOR))
            if not qty:
                state="not_affordable";break
            entry,entry_day,entry_i=op,ds,i
            cash-=entry*(1+cost)*qty
            state="holding"
        elif (day==fixed or days[i-1].isoformat() in ticket.get("exit_close_signals",())
              or (time_stop is not None and i-entry_i>=time_stop)):
            if not row or row.get("open") is None:
                state="data_missing";break
            proceeds=_dec(row["open"])*(1-cost)*qty
            return {"status":"closed","shares":qty,"cash":float(cash+proceeds),
                    "entry_day":entry_day,"exit_day":ds,"realized_pnl":float(cash+proceeds-_dec(capital)),
                    "unrealized_pnl":None}
    if not qty and cut>=last and state=="awaiting_signal":
        state="unfilled"
    mark=None
    if state=="holding":
        day=max(d for d in days if d<=cut).isoformat()
        row=bars.get(day,{})
        if row.get("close") is not None:
            mark=float(cash+_dec(row["close"])*(1-cost)*qty-_dec(capital))
        else:
            state="data_missing"
    return {"status":state,"shares":qty,"cash":float(cash),"entry_day":entry_day,
            "realized_pnl":None,"unrealized_pnl":mark}
