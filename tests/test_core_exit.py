import unittest
from datetime import date, timedelta
from research.core_exit import decision, replay

class CoreExitTests(unittest.TestCase):
  def test_weak_peak_not_armed(self):
    self.assertEqual(decision('trail_10_15',79,None,0,124,100,1),1)

  def test_exact_thresholds_and_direct_exit(self):
    self.assertEqual(decision('either_10_15',270,250,0,300,100,1),.5)
    self.assertEqual(decision('either_10_15',255,250,0,300,100,1),0)

  def test_bounce_does_not_restore(self):
    self.assertEqual(decision('either_10_15',295,250,0,300,100,.5),.5)

  def test_two_completed_weeks(self):
    self.assertEqual(decision('sma',99,100,1,100,100,1),.5)
    self.assertEqual(decision('sma',99,100,2,100,100,.5),0)
    self.assertEqual(decision('sma',100,100,2,100,100,.5),.5)

  def test_gap_and_incomplete_week(self):
    d=date(2020,1,3)
    bars=[(d+timedelta(weeks=i),100,100) for i in range(20)]
    friday=d+timedelta(weeks=20)
    bars += [(friday,100,150),(friday+timedelta(weeks=1),150,112),
             (friday+timedelta(days=10),85,86)]
    x=replay(bars,friday,bars[-1][0],'trail_10_15',0,0)
    self.assertEqual(x['events'][-1],((friday+timedelta(weeks=1)).isoformat(),bars[-1][0].isoformat(),'exit',0,85))
    self.assertAlmostEqual(x['return_pct'],-15.)
    self.assertEqual(replay(bars,friday,bars[-2][0],'trail_10_15')['full_exits'],0)

if __name__=='__main__': unittest.main()
