"""Weekly core exit research, not a live signal or order router.

CSV contract: ascending KRX dates, opens and closes on one consistent price basis,
explicit complete session calendar from source, no intraday/NXT rows.
"""
import argparse
import csv
import json
from datetime import date, timedelta

RULES = {
  'hold': (False, 0, 0),
  'sma': (True, 0, 0),
  'trail_10_15': (False, 10, 15),
  'either_10_15': (True, 10, 15),
  'either_15_20': (True, 15, 20),
}
PROFIT_ARM = 25

def decision(rule, close, sma, below_weeks, peak, entry, fraction):
  """A lower target is persistent; a bounce never restores sold units."""
  use_sma, first, full = RULES[rule]
  target = fraction
  if use_sma and sma is not None and close < sma:
    target = min(target, 0 if below_weeks >= 2 else .5)
  if full and peak >= entry * (1 + PROFIT_ARM / 100):
    if close <= peak * (100 - full) / 100:
      target = 0
    elif close <= peak * (100 - first) / 100:
      target = min(target, .5)
  return target

def load(path):
  with open(path, encoding='utf-8-sig', newline='') as f:
    bars = tuple((date.fromisoformat(r['date']), float(r['open']), float(r['close'])) for r in csv.DictReader(f))
  if not bars or any(d.weekday() > 4 or not (0 < o < float('inf') and 0 < c < float('inf')) for d,o,c in bars):
    raise ValueError('Invalid session or price')
  if any(a[0] >= b[0] for a,b in zip(bars,bars[1:])):
    raise ValueError('Sessions must be strictly increasing')
  return bars

def week(d):
  return d - timedelta(days=d.weekday())

def replay(bars, start, end, rule, cost_buy=.00125, cost_sell=.00125):
  if not (0 <= cost_buy < 1 and 0 <= cost_sell < 1):
    raise ValueError('Invalid costs')
  cash, qty, initial_qty, fraction = 1., 0., 0., 0.
  peak = entry = 0.
  highs, below, above, pend = [], 0, 0, None
  peak_value, max_dd = 1., 0.
  curve, events = [], []
  for i,(d,o,c) in enumerate(bars):
    if d > end:
      break
    active = d >= start
    if active:
      if not curve:
        pend = (1., d, 'start')
      if pend is not None:
        target, signal, reason = pend
        if target == 1.:
          qty = cash / (o * (1+cost_buy))
          initial_qty, entry, peak, cash = qty, o, o, 0.
        else:
          newqty = initial_qty * target
          cash += (qty-newqty) * o * (1-cost_sell)
          qty = newqty
        fraction = target
        events.append((signal.isoformat(), d.isoformat(), reason, target, o))
        pend = None
      v = cash+qty*c
      peak_value = max(peak_value,v)
      max_dd = min(max_dd,v/peak_value-1)
      curve.append((d.isoformat(),v,fraction))
    # Do not use an incomplete last week. The next row's price is never used here.
    complete = d.weekday() == 4 or (i+1 < len(bars) and bars[i+1][0] <= end and week(bars[i+1][0]) != week(d))
    if not complete:
      continue
    recent = highs[-4:]
    highs.append(c)
    sma = sum(highs[-20:])/20 if len(highs)>=20 else None
    below = below+1 if sma is not None and c<sma else 0
    above = above+1 if sma is not None and c>sma else 0
    if not active or rule=='hold':
      continue
    if fraction:
      peak=max(peak,c)
      target=decision(rule,c,sma,below,peak,entry,fraction)
      if target<fraction:
        pend=(target,d,'exit')
        if target==0:
          above=0
    elif above>=2 and len(recent)==4 and c>max(recent):
      pend=(1.,d,'reentry')
      above=0
  if not curve:
    raise ValueError('No active sessions')
  return {'return_pct':100*(curve[-1][1]-1),'max_drawdown_pct':100*max_dd,
          'full_exits':sum(e[3]==0 for e in events),'reentries':sum(e[2]=='reentry' for e in events),
          'partial_exits':sum(e[3]==.5 for e in events),
          'exposure_pct':100*sum(r[2] for r in curve)/len(curve),'curve':curve,'events':events}

def main():
  p=argparse.ArgumentParser(description=__doc__)
  p.add_argument('csv')
  p.add_argument('start',type=date.fromisoformat)
  p.add_argument('end',type=date.fromisoformat)
  p.add_argument('--cost-bps-per-side',type=float,default=12.5)
  a=p.parse_args()
  rows=load(a.csv)
  c=a.cost_bps_per_side/10000
  print(json.dumps({r: replay(rows,a.start,a.end,r,c,c) for r in RULES},ensure_ascii=False))
if __name__=='__main__':
  main()
