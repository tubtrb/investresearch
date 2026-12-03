import unittest
from datetime import date
from research.cash_reentry import capped_hold, entry_limit, net_floor, sleeve

class RiskSizingTests(unittest.TestCase):
  def test_round_sell_floor_and_cost(self):
    self.assertEqual(net_floor(1_166_000,.00125,1000),1_168_000)
    self.assertEqual(net_floor(100,0,1),100)

  def test_budget_sizing(self):
    self.assertEqual(entry_limit(100,3,.10),.3)
    self.assertEqual(entry_limit(100,20,.10),1)
    with self.assertRaises(ValueError):
      entry_limit(100,3,0)

  def test_sleeve_size_is_not_a_recurring_cap(self):
    r={'curve':[('a',1.,1),('b',3.,1),('c',1.,1)]}
    ret,dd,max_sleeve=sleeve(r,.5)
    self.assertEqual(ret,0.)
    self.assertEqual(dd,-50.)
    self.assertEqual(max_sleeve,75.)

  def test_weekly_trim_next_open_no_refill(self):
    bars=[(date(2026,1,2),100,200),(date(2026,1,5),200,100),
          (date(2026,1,9),100,100),(date(2026,1,12),100,100)]
    ret,dd,peak,trims=capped_hold(bars,bars[0][0],bars[-1][0],.5,0)
    self.assertAlmostEqual(ret,12.5)
    self.assertAlmostEqual(dd,-25.)
    self.assertEqual(trims,1)

if __name__=='__main__': unittest.main()
