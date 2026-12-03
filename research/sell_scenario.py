"""Portfolio overlay for weekly core-exit research. Does not place orders."""
import argparse
from datetime import date
from .core_exit import RULES, decision, load, week

def replay_capped(bars,start,end,rule,cap,cost=.00125):
  if not (0 < cap <= 1 and 0 <= cost < 1):
    raise ValueError('Invalid cap or costs')
  cash,qty,state,peak,entry,below,above=1.,0.,0.,0.,0.,0,0
  closes,events=[],[]
  endnav,top,dd,max_weight=1.,1.,0.,0.
  pending,trim,initialized=None,False,False
  for i,(d,o,c) in enumerate(bars):
    if d>end:
      break
    active=d>=start
    if active:
      if not initialized:
        pending=(1.,'start')
        initialized=True
      if pending:
        target,reason=pending
        if target==1.:
          budget=cash*cap
          qty=budget/(o*(1+cost))
          cash-=budget
          peak=entry=o
        else:
          sold=qty*(1-target/state)
          qty-=sold
          cash+=sold*o*(1-cost)
        state=target
        events.append((d.isoformat(),reason,state,o))
        pending=None
      if trim and qty:
        excess=(qty*o-cap*(cash+qty*o))/(1-cap*cost)
        if excess>1e-12:
          qty-=excess/o
          cash+=excess*(1-cost)
          events.append((d.isoformat(),'cap_trim',state,o))
      endnav=cash+qty*c
      top=max(top,endnav)
      dd=min(dd,endnav/top-1)
      max_weight=max(max_weight,qty*c/endnav)
    complete=d.weekday()==4 or (i+1<len(bars) and bars[i+1][0]<=end and week(bars[i+1][0])!=week(d))
    trim=False
    if not complete:
      continue
    recent=closes[-4:]
    closes.append(c)
    sma=sum(closes[-20:])/20 if len(closes)>=20 else None
    below=below+1 if sma is not None and c<sma else 0
    above=above+1 if sma is not None and c>sma else 0
    if not active:
      continue
    trim=qty*c/endnav>cap+1e-12
    if rule=='hold':
      continue
    if state:
      peak=max(peak,c)
      target=decision(rule,c,sma,below,peak,entry,state)
      if target<state:
        pending=(target,'technical_exit')
        if target==0:
          above=0
    elif above>=2 and len(recent)==4 and c>max(recent):
      pending=(1.,'reentry')
      above=0
  if not initialized:
    raise ValueError('No active sessions')
  return {'return_pct':100*(endnav-1),'max_drawdown_pct':100*dd,
          'max_weight_pct':100*max_weight,'events':events}

def main():
  p=argparse.ArgumentParser(description=__doc__)
  p.add_argument('csv')
  p.add_argument('start',type=date.fromisoformat)
  p.add_argument('end',type=date.fromisoformat)
  a=p.parse_args()
  bars=load(a.csv)
  for cap in (.5,.7,1):
    for rule in RULES:
      if rule=='trail_10_15':
        continue
      r=replay_capped(bars,a.start,a.end,rule,cap)
      print(cap,rule,*(round(r[x],2) for x in ('return_pct','max_drawdown_pct','max_weight_pct')),
            sum(e[1]=='technical_exit' and e[2]==0 for e in r['events']))
if __name__=='__main__':
  main()
