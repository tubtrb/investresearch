import unittest
from datetime import date, timedelta
from research.core_exit import replay
from research.cash_reentry import capped_hold
from research.sell_scenario import replay_capped

class SellScenarioTests(unittest.TestCase):
  def test_no_cap_matches_prior_core_replay(self):
    d=date(2020,1,3)
    bars=[(d+timedelta(weeks=i),100,100) for i in range(20)]
    first=d+timedelta(weeks=20)
    bars.extend([(first,100,150),(first+timedelta(weeks=1),150,114),
                 (first+timedelta(days=10),85,86)])
    x=replay(bars,first,bars[-1][0],'either_10_15')
    y=replay_capped(bars,first,bars[-1][0],'either_10_15',1)
    self.assertAlmostEqual(x['return_pct'],y['return_pct'])
    self.assertAlmostEqual(x['max_drawdown_pct'],y['max_drawdown_pct'])
    self.assertEqual(y['events'][-1],(bars[-1][0].isoformat(),'technical_exit',0,85))

  def test_hold_cap_matches_standalone_and_no_weekday_lookahead(self):
    d=date(2026,1,2)
    bars=[(d,100,200),(d+timedelta(days=3),200,100)]
    x=replay_capped(bars,d,bars[-1][0],'hold',.5)
    y=capped_hold(bars,d,bars[-1][0],.5)
    self.assertAlmostEqual(x['return_pct'],y[0])
    self.assertEqual(x['events'][-1][0],bars[-1][0].isoformat())
    self.assertEqual(x['events'][-1][1],'cap_trim')

if __name__=='__main__': unittest.main()
