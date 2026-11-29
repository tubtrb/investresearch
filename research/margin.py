"""Stage 1 macro context: market margin-loan balances, never a scored vote."""
from datetime import date, timedelta
from math import isfinite
from zoneinfo import ZoneInfo
from .backtest import stamp

MARKETS = ("KOSPI", "KOSDAQ")


def margin_dashboard(payload, cutoff, completed):
    sessions = list(dict.fromkeys(s.astimezone(ZoneInfo("Asia/Seoul")).date()
                                  for s in completed))
    seen = {}
    for row in payload.get("observations",[]):
        market, d = row["market"], date.fromisoformat(row["day"])
        avail = stamp(row["available_at"])
        v = row["balance_krw"]
        source = row["source"]
        if (market not in MARKETS or type(v) not in (int,float) or not isfinite(v) or v<=0
                or not isinstance(source,str) or not source.strip()
                or avail.astimezone(ZoneInfo("Asia/Seoul")).date() < d):
            raise ValueError("Invalid sourced margin balance")
        if avail > cutoff or d not in sessions:
            continue
        key = market,d
        existing = seen.get(key)
        if existing and avail == existing[0]:
            raise ValueError("Ambiguous duplicate margin vintage")
        if not existing or avail>existing[0]:
            seen[key]=(avail,v,source,row.get("precision","reported"))
    result = {}
    for m in MARKETS:
        latest = next((d for d in reversed(sessions) if (m,d) in seen), None)
        if latest is None:
            result[m]={"status":"missing","latest":None,"change_5_pct":None,"change_20_pct":None}
            continue
        a,v,src,precision = seen[m,latest]
        last_i = sessions.index(latest)
        changes = {}
        for n in (5,20):
            prev = seen.get((m,sessions[last_i-n])) if last_i>=n else None
            changes[f"change_{n}_pct"]=(v/prev[1]-1)*100 if prev and prev[2]==src and prev[3]==precision else None
        result[m]={"status":"stale" if sessions[-1]-latest>timedelta(days=7) else "ok",
                   "day":latest.isoformat(),"available_at":a.isoformat(),"latest":v,
                   "balance_trillion_krw":v/1e12,"source":src,"precision":precision,**changes}
    return {"mode":"context_only","scored":False,"markets":result}
