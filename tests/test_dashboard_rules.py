from datetime import date, timedelta
import json
from pathlib import Path
import unittest
from research.backtest import stamp
from research.breakout import study
from research.margin import margin_dashboard
from research.paper import replay
from research.report import build, core_context
from research.valuation import PIE


class DashboardRules(unittest.TestCase):
    def test_pie_reproduction_and_inverse(self):
        p=PIE(.1008,.212,.36,98.66e12,706799093,1.25)
        periods=[(.25,101.826e12,26.045e12,0),(1.25,313.703e12,130.079e12,0)]
        value=p.value(periods,34.639e12)
        self.assertEqual(round(value/10000,1),82.9)
        self.assertAlmostEqual(p.implied_ebit(periods,value)/1e12,34.639)
        self.assertGreater(p.value(periods,34.639e12,60e12,1),value)

    def test_paper_operates_on_next_open_and_keeps_cash(self):
        days=["2026-11-30","2026-12-01","2026-12-02","2026-12-03"]
        bars={days[1]:{"open":50000,"close":51000},days[2]:{"close":52000},
              days[3]:{"open":53000}}
        ticket=dict(entry_start=days[0],entry_end=days[2],final_open=days[3],
                    prior_close_signals={days[0]:[49800,50200]})
        h=replay(days,bars,ticket,days[1])
        self.assertEqual(h["shares"],1997)
        self.assertEqual(h["cash"],225.)
        self.assertIsNone(h["realized_pnl"])
        self.assertEqual(replay(days,bars,ticket,days[3])["status"],"closed")
        self.assertEqual(replay(days,{},ticket,days[3])["status"],"data_missing")

    def test_breakout_has_no_next_open_for_unobserved_week(self):
        days=["2026-11-02","2026-11-03","2026-11-04","2026-11-05","2026-11-06","2026-11-09","2026-11-10"]
        quotes=[(10,11,9,10),(10,11,9,10),(11,13,11,12),(12,14,11,13),(13,17,12,14),(14,15,11,12),(12,13,10,11)]
        rows=[dict(day=d,open=o,high=h,low=l,close=c,volume=1) for d,(o,h,l,c) in zip(days,quotes)]
        p=dict(sessions=days,series=[dict(symbol="SYN",venue="KRX",source="synthetic",bars=rows)])
        cs=study(p,lookback=2,horizon=2,min_turnover=0)["cases"]
        self.assertEqual(cs[0]["signal_day"],days[2])
        self.assertEqual(cs[0]["trades"]["next_open"]["entry_day"],days[3])
        self.assertEqual(cs[0]["trades"]["week_last_open"]["entry_day"],days[4])
        self.assertEqual(cs[0]["trades"]["next_week_open"]["entry_day"],days[5])
        p["sessions"]=days[:-1]; p["series"][0]["bars"]=rows[:-1]
        self.assertEqual(study(p,lookback=2,horizon=2,min_turnover=0)["ordinary"]["next_open"]["pending"],1)

    def test_margin_waits_for_availability_and_preserves_source(self):
        ds=[date(2026,11,1)+timedelta(days=i) for i in range(6)]
        rows=[dict(market="KOSPI",day=d.isoformat(),balance_krw=v,source="data",
                   available_at=d.isoformat()+"T18:00:00+09:00") for d,v in [(ds[0],20e12),(ds[-1],18e12)]]
        closes=[stamp(d.isoformat()+"T15:30:00+09:00") for d in ds]
        early=margin_dashboard(dict(observations=rows),closes[-1],closes)
        self.assertEqual(early["markets"]["KOSPI"]["latest"],20e12)
        late=margin_dashboard(dict(observations=rows),stamp("2026-11-06T19:00:00+09:00"),closes)
        self.assertAlmostEqual(late["markets"]["KOSPI"]["change_5_pct"],-10)
        self.assertFalse(late["scored"])
        self.assertEqual(late["markets"]["KOSDAQ"]["status"],"missing")

    def test_bundle_does_not_merge_core_and_paper(self):
        payload=json.loads((Path(__file__).resolve().parents[1]/"examples/staged-research.json").read_text())
        result=build({"research":payload})
        self.assertEqual(result["core"]["status"],"wait")
        self.assertEqual(result["macro_lights"]["light"],"unknown")
        self.assertEqual(result["paper_cases"],[])
        self.assertEqual(core_context(dict(index_structure="rejected",stock_foreign_flow="weaker",
                                           net_exit_nonloss=True,price_band_reached=True)),"review_tranche")


if __name__=="__main__":
    unittest.main()
