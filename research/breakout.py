"""52-week breakout cohort study on labeled daily exchange observations; no orders."""
from __future__ import annotations
import argparse
from datetime import date
import json
from math import isfinite
from pathlib import Path
from statistics import fmean, median

ARMS = ("next_open", "week_last_open", "next_week_open")


def _summarize(rows):
    filled = [x for x in rows if x["state"] == "simulated"]
    return dict(eligible=len(rows), filled=len(filled),
                unfilled=sum(x["state"] == "condition_not_met" for x in rows),
                missing=sum(x["state"] == "data_missing" for x in rows),
                pending=sum(x["state"] == "pending" for x in rows),
                **{key: (fmean(x[key] for x in filled) if filled else None)
                   for key in ("net", "target_only", "bracket", "target_touched", "positive")},
                median_net=median(x["net"] for x in filled) if filled else None,
                worst_net=min((x["net"] for x in filled), default=None))


def study(payload, lookback=252, horizon=15, cooldown=20, min_turnover=1e9, fee=.0015):
    if min(lookback, horizon, cooldown) < 1 or not 0 <= fee < 1 or not 0 <= min_turnover:
        raise ValueError("Invalid study parameters")
    days = [date.fromisoformat(x) for x in payload["sessions"]]
    if not days or days != sorted(set(days)):
        raise ValueError("Use a complete, unique, ordered exchange calendar")
    end = {}
    for i, d in enumerate(days):
        end[d.isocalendar()[:2]] = i
    date_to_idx = {d: i for i, d in enumerate(days)}
    start = date.fromisoformat(payload.get("start", days[0].isoformat()))
    net_factor = (1-fee)/(1+fee)
    cases = []
    for company in payload["series"]:
        sym, venue, source = (company[k] for k in ("symbol", "venue", "source"))
        if not all(isinstance(v, str) and v.strip() for v in (sym, venue, source)):
            raise ValueError("Symbol, venue and source required")
        bars = [None]*len(days)
        occupied = set()
        for row in company["bars"]:
            d = date.fromisoformat(row["day"])
            if d not in date_to_idx or d in occupied:
                raise ValueError(f"Missing calendar or duplicate bar: {sym}/{d}")
            occupied.add(d)
            o,h,l,c,v = [row[k] for k in ("open","high","low","close","volume")]
            if not all(type(x) in (int,float) and isfinite(x) for x in (o,h,l,c,v)):
                raise ValueError("Invalid OHLCV")
            if v == 0:
                continue  # no tradable daily bar, never compress the exchange calendar
            if not (0 < l <= min(o,c) <= max(o,c) <= h and v > 0):
                raise ValueError(f"Invalid price ordering: {sym}/{d}")
            bars[date_to_idx[d]] = (o,h,l,c,v)
        last = -cooldown
        for i in range(lookback,len(days)):
            if days[i] < start or i-last < cooldown or not bars[i]:
                continue
            past = [j for j in bars[i-lookback:i] if j]
            recent = [j[3]*j[4] for j in bars[max(0,i-20):i] if j]
            if len(past) < max(1,lookback-7) or (min_turnover and
                   (len(recent)<18 or median(recent)<min_turnover)):
                continue
            level = max(j[1] for j in past)
            if bars[i][3] <= level:
                continue
            last = i
            w = end[days[i].isocalendar()[:2]]
            entries = (i+1, w if i<w and bars[w-1] and bars[w-1][3]>=level else None,
                       w+1 if bars[w] and bars[w][3]>=level else None)
            trades = {}
            for arm,e in zip(ARMS,entries):
                if w+horizon >= len(days):
                    trades[arm] = {"state":"pending"}
                    continue
                if e is None:
                    need = (w-1 if arm == "week_last_open" and i<w else
                            w if arm == "next_week_open" else None)
                    state = "data_missing" if need is not None and bars[need] is None else "condition_not_met"
                    trades[arm] = {"state":state}
                    continue
                path = bars[e:e+horizon]
                if any(j is None for j in path):
                    trades[arm] = {"state":"data_missing"}
                    continue
                entry = path[0][0]
                target, stop = entry*1.03/net_factor,entry*.95/net_factor
                end_px = path[-1][3]
                touched = any(j[1]>=target for j in path)
                exit_px, same_bar = end_px, False
                for o,h,l,_,_ in path:
                    if o<=stop: exit_px=o; break
                    if o>=target: exit_px=target; break
                    if l<=stop: exit_px=stop; same_bar=h>=target; break
                    if h>=target: exit_px=target; break
                net = end_px/entry*net_factor-1
                trades[arm] = {"state":"simulated","entry_day":days[e].isoformat(),
                               "exit_day":days[e+horizon-1].isoformat(),"entry":entry,"net":net,
                               "positive":net>0,"target_touched":touched,
                               "target_only":.03 if touched else net,
                               "bracket":exit_px/entry*net_factor-1,"same_bar_stop_first":same_bar,
                               "adverse":min(j[2] for j in path)/entry-1,
                               "daily_net":[j[3]/entry*net_factor-1 for j in path]}
            cases.append(dict(symbol=sym,venue=venue,source=source,tag=company.get("tag","ordinary"),
                              signal_day=days[i].isoformat(),breakout_level=level,trades=trades))
    ordinary = [e for e in cases if e["tag"]=="ordinary"]
    def totals(events):
        return {k:_summarize([e["trades"][k] for e in events]) for k in ARMS}
    pairs = {k:totals([e for e in ordinary if all(e["trades"][x]["state"]=="simulated"
             for x in ("next_open",k))]) for k in ARMS[1:]}
    grouped = {t:totals([e for e in cases if e["tag"]==t]) for t in sorted({e["tag"] for e in cases})}
    return {"mode":"historical_simulation","configured_series":len(payload["series"]),
            "ordinary":totals(ordinary),"tags":grouped,"paired":pairs,"cases":cases}


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--input",required=True,type=Path)
    args=cli.parse_args()
    print(json.dumps(study(json.loads(args.input.read_text())),ensure_ascii=False,indent=2,allow_nan=False))


if __name__=="__main__":
    main()
