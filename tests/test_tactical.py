from copy import deepcopy
import json
from pathlib import Path
import unittest

from research.report import build
from research.tactical import check_entry_window, evaluate

DAY = "2026-01-30"
CLOSE = DAY + "T15:30:00+09:00"
CUTOFF = DAY + "T16:00:00+09:00"


def fixture():
    base = dict(day=DAY, venue="KRX", session="regular", status="final",
                source="synthetic test", available_at=DAY + "T15:35:00+09:00")
    flow = dict(**base, symbol="SYN", scope="stock_foreign_cash", unit="shares",
                window="session_total", net=-5)
    prior = dict(flow, day="2026-01-29", net=100, available_at="2026-01-29T15:35:00+09:00")
    return dict(day=DAY, symbol="SYN", stock=dict(base, symbol="SYN", high=134, close=131),
                index=dict(base, symbol="KOSPI", open=6000, close=5990),
                levels=dict(support=127, reclaim=130, resistance_low=133, resistance_high=134,
                            minimum_exit=117, known_at="2026-01-29T18:00:00+09:00"),
                cost=dict(basis=116, sell_cost_pct="0.20"),
                foreign_flow=dict(current=flow, reference=prior))


class Tactical(unittest.TestCase):
    def check(self, ticket):
        return evaluate(ticket, CUTOFF, CLOSE)

    def test_exclusive_and_defense_precedes_profit(self):
        ticket = fixture()
        self.assertEqual(self.check(ticket)["review_units"], 2)
        ticket["stock"]["close"] = 126
        result = self.check(ticket)
        self.assertEqual(result["status"], "review_defense")
        self.assertEqual(result["review_units"], 3)
        self.assertTrue(result["conditions"]["profit"])

    def test_resistance_close_at_level_not_rejection(self):
        ticket = fixture()
        ticket["stock"]["close"] = 133
        self.assertEqual(self.check(ticket)["review_units"], 0)

    def test_support_equality_not_defensive(self):
        ticket = fixture()
        ticket["stock"].update(high=129, close=127)
        self.assertEqual(self.check(ticket)["review_units"], 0)

    def test_small_drop_in_buying_is_not_confirmation(self):
        ticket = fixture()
        ticket["foreign_flow"]["current"]["net"] = 98
        self.assertIsNone(self.check(ticket)["conditions"]["foreign_flow_weaker"])
        self.assertEqual(self.check(ticket)["review_units"], 0)
        ticket["foreign_flow"].update(minimum_positive_drop_pct=10,
                                      threshold_known_at="2026-01-29T18:00:00+09:00")
        self.assertIs(self.check(ticket)["conditions"]["foreign_flow_weaker"], False)
        ticket["foreign_flow"]["current"]["net"] = 89
        self.assertEqual(self.check(ticket)["review_units"], 2)

    def test_scope_and_provisional_are_not_evidence(self):
        for key, value in [("venue", "KRX+NXT"), ("status", "provisional"),
                           ("session", "after"), ("unit", "krw"), ("symbol", "OTHER"),
                           ("source", "other"), ("window", "auction"),
                           ("day", "2026-01-29")]:
            ticket = fixture()
            ticket["foreign_flow"]["current"][key] = value
            self.assertIsNone(self.check(ticket)["conditions"]["foreign_flow_weaker"], key)
            self.assertEqual(self.check(ticket)["review_units"], 0, key)

    def test_after_cutoff_and_intraday_rejected(self):
        for point in (DAY + "T18:00:00+09:00", DAY + "T15:20:00+09:00"):
            ticket = fixture()
            ticket["stock"]["available_at"] = point
            self.assertEqual(self.check(ticket)["review_units"], 0)
        ticket = fixture()
        ticket["stock"]["session"] = "after"
        self.assertEqual(self.check(ticket)["review_units"], 0)
        ticket = fixture()
        ticket["levels"]["known_at"] = CLOSE
        self.assertEqual(self.check(ticket)["review_units"], 0)

    def test_non_profit_and_missing_cost_keep_hold(self):
        ticket = fixture()
        ticket["cost"]["basis"] = 131
        self.assertEqual(self.check(ticket)["review_units"], 0)
        del ticket["cost"]
        self.assertIsNone(self.check(ticket)["conditions"]["cost_allows_review"])

    def test_index_confirmation_required_for_profit(self):
        ticket = fixture()
        ticket["index"]["close"] = 6000
        self.assertEqual(self.check(ticket)["review_units"], 0)

    def test_entry_window_does_not_assume_weekend_session(self):
        dates = ["2026-12-04", "2026-12-07", "2026-12-08"]
        self.assertEqual(check_entry_window(dates, dates[0], dates[0])["status"], "blocked")
        self.assertEqual(check_entry_window(dates, dates[0], dates[1]),
                         {"status": "feasible", "first_entry": dates[1]})
        self.assertEqual(check_entry_window(dates[::-1], dates[0], dates[1])["status"], "unknown")

    def test_report_uses_real_cutoff_and_keeps_public_payload_read_only(self):
        research = json.loads((Path(__file__).resolve().parents[1] /
                               "examples/staged-research.json").read_text())
        ticket = fixture()
        payload = dict(research=research, tactical=ticket)
        old = deepcopy(payload)
        self.assertEqual(build(payload)["core"]["tactical"]["review_units"], 0)
        self.assertEqual(payload, old)
        research["cutoff"] = CUTOFF
        self.assertEqual(build(payload)["core"]["tactical"]["review_units"], 2)
        self.assertNotIn("basis", build(payload)["core"]["tactical"])
