"""Research only: cost-adjusted recovery to flat and initial cash sleeves."""
import argparse
import statistics
from datetime import date
from math import ceil
from .core_exit import load, replay, week

def net_floor(cost_basis, proportional_sell_cost, tick):
  if not (cost_basis > 0 and 0 <= proportional_sell_cost < 1 and tick > 0):
    raise ValueError('Invalid cost basis, sell cost or tick')
  return ceil((cost_basis / (1-proportional_sell_cost)) / tick) * tick

def entry_limit(nav, loss_budget, gap):
  if not (nav > 0 and loss_budget >= 0 and 0 < gap <= 1):
    raise ValueError('Invalid risk inputs')
  return min(1, loss_budget / (nav * gap))

def recovery_events(bars, start, end, cost=.00125, horizon=20):
  """Monthly proxy cost bases, debounced. No user-portfolio attribution."""
  result, busy_to = [], -1
  for i,(anchor,op,_) in enumerate(bars):
    if anchor < start or anchor > end or i < 59 or i <= busy_to:
      continue
    if bars[i-1][0].month == anchor.month:
      continue
    basis = op*(1+cost)
    min_close, signal = basis, None
    for j in range(i+1,min(i+81,len(bars)-horizon-1)):
      d,_,c=bars[j]
      if bars[j+horizon+1][0] > end:
        break
      if min_close <= basis*.95 and c*(1-cost) >= basis:
        signal=j
        break
      min_close=min(min_close,c)
    if signal is None:
      continue
    j=signal
    nxt=bars[j+1][1]
    ma20=statistics.mean(b[2] for b in bars[j-19:j+1])
    ma60=statistics.mean(b[2] for b in bars[j-59:j+1])
    strong=bars[j][2]>ma20>ma60
    busy_to=j+horizon+1
    fillable=nxt*(1-cost)>=basis
    result.append({
      'anchor':anchor.isoformat(),'signal':bars[j][0].isoformat(),'fill_day':bars[j+1][0].isoformat(),
      'basis':basis,'next_open':nxt,'would_fill_at_open':fillable,'trend_20_over_60':strong,
      'hold_vs_cash_pct':100*(bars[j+horizon+1][1]/nxt-1) if fillable else None,
      'worst_close_vs_cash_pct':100*(min(b[2] for b in bars[j+1:j+horizon+1])/nxt-1) if fillable else None
    })
  return result

def sleeve(result, weight):
  if not 0<=weight<=1:
    raise ValueError('Invalid initial weight')
  peak=1.
  dd=0.
  max_stock=0.
  for _,value,fraction in result['curve']:
    nav=1-weight+weight*value
    peak=max(peak,nav)
    dd=min(dd,nav/peak-1)
    # Percentage of value assigned to investment sleeve, not exact stock
    # exposure after a partial sale within the sleeve.
    max_stock=max(max_stock,weight*value/nav)
  return (100*(nav-1),100*dd,100*max_stock)

def capped_hold(bars, start, end, cap, cost=.00125):
  """Buy initial sleeve, then trim at the next open after weekly breach.
  No top-ups; a between-check breach is still possible.
  """
  if not (0 < cap<=1 and 0 <= cost < 1):
    raise ValueError('Invalid cap or costs')
  cash, qty, peak, dd, max_weight = 1., 0., 1., 0., 0.
  first, trim, trims = True, False, 0
  for i,(d,o,c) in enumerate(bars):
    if d<start:
      continue
    if d>end:
      break
    if first:
      qty=cap/(o*(1+cost))
      cash=1-cap
      first=False
    if trim:
      excess=(qty*o-cap*(cash+qty*o))/(1-cap*cost)
      if excess>0:
        qty-=excess/o
        cash+=excess*(1-cost)
        trims+=1
    nav=cash+qty*c
    weight=qty*c/nav
    peak=max(peak,nav)
    dd=min(dd,nav/peak-1)
    max_weight=max(max_weight,weight)
    complete=d.weekday()==4 or (i+1<len(bars) and bars[i+1][0]<=end and week(bars[i+1][0])!=week(d))
    trim=complete and weight>cap+1e-12
  if first:
    raise ValueError('No active sessions')
  return 100*(nav-1),100*dd,100*max_weight,trims

def main():
  p=argparse.ArgumentParser(description=__doc__)
  p.add_argument('csv')
  p.add_argument('start',type=date.fromisoformat)
  p.add_argument('end',type=date.fromisoformat)
  a=p.parse_args()
  rows=load(a.csv)
  e=recovery_events(rows,a.start,a.end)
  for strong in (True,False):
    group=[r for r in e if r['trend_20_over_60']==strong]
    filled=[r for r in group if r['would_fill_at_open']]
    returns=[r['hold_vs_cash_pct'] for r in filled]
    print('recovery',strong,len(group),len(filled),sum(r>0 for r in returns),
          round(statistics.mean(returns),2) if returns else None,
          sum(r['worst_close_vs_cash_pct']<=-5 for r in filled))
  for rule in ('hold','either_10_15'):
    r=replay(rows,a.start,a.end,rule)
    for weight in (.5,.7,1.):
      print('initial sleeve',rule,weight,*(round(x,2) for x in sleeve(r,weight)))

  for cap in (.5,.7,1):
    print('weekly cap no refill',cap,*(round(x,2) for x in capped_hold(rows,a.start,a.end,cap)))

if __name__=='__main__':
  main()
