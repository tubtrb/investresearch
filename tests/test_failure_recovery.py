import unittest
from datetime import date, timedelta
from decimal import Decimal as D

from research.failure_recovery import Session, replay


EPOCH = date(2025, 1, 1)


def make_sessions(prices):
    """Use synthetic ordered session labels; None marks missing data."""
    return [
        Session(EPOCH + timedelta(days=i), D(row[0]) if row[0] else None,
                D(row[1]) if row[1] else None, row[2] if len(row) > 2 else True)
        for i, row in enumerate(prices)
    ]


class FrozenSupportTest(unittest.TestCase):
    def execute(self, tail, **kwargs):
        shares = kwargs.pop("current_shares", 56)
        return replay(make_sessions([(100, 100)] * 20 + tail), support=D(100),
                      episode_start=EPOCH + timedelta(days=20),
                      baseline_shares=56, current_shares=shares, **kwargs)

    def test_two_strict_closes_then_next_eligible_open(self):
        tail = [(110, 99), (99, 100), (99, 99), (98, 98), (90, 88, False), (87, 97)]
        result = self.execute(tail, current_shares=53, prior_verified_net_sales=D(300))
        self.assertEqual(result.target_residual_pct, 46)
        self.assertEqual(result.target_residual_shares, 25)
        self.assertEqual(result.end_shares, 25)
        self.assertEqual(result.failure_confirmed, EPOCH + timedelta(days=23))
        self.assertEqual(result.fills[0].day, EPOCH + timedelta(days=25))
        self.assertEqual(result.fills[0].shares, 28)
        self.assertEqual(result.fills[0].price, D(87))

    def test_missing_close_breaks_streak(self):
        result = self.execute([(102, 99), (99, None), (99, 98), (97, 102)])
        self.assertEqual(result.state, "watching_failure")
        self.assertEqual(result.fills, ())

    def test_signal_does_not_execute_at_its_close(self):
        result = self.execute([(101, 99), (98, 97)])
        self.assertEqual(result.state, "wait_reduction_open")
        self.assertEqual(result.fills, ())

    def test_reentry_requires_two_consecutive_strict_closes_and_next_open(self):
        tail = [(105, 99), (99, 98), (100, 101), (100, 100),
                (105, 106), (107, 108), (113, None)]
        result = self.execute(tail, current_shares=53, prior_verified_net_sales=D(300),
                              buy_cost_rate=D(".01"), sell_cost_rate=D(".01"))
        self.assertEqual(result.state, "reentry_complete")
        self.assertEqual(result.recovery_confirmed, EPOCH + timedelta(days=25))
        self.assertEqual(result.fills[1].day, EPOCH + timedelta(days=26))
        self.assertEqual(result.cumulative_net_sales, D(3072))
        self.assertEqual(result.maximum_reentry_cash, D(1536))
        self.assertEqual(result.fills[1].shares, 13)
        self.assertEqual(result.fills[1].net_cash, D("-1483.69"))
        self.assertEqual(self.execute(tail + [(110,110)] * 5, current_shares=53,
                                     prior_verified_net_sales=D(300), buy_cost_rate=D(".01"),
                                     sell_cost_rate=D(".01")).fills, result.fills)

    def test_support_reclaim_without_sma20_does_not_reenter(self):
        prices = [(120, 120)] * 20 + [(99, 99), (98, 98), (100, 101), (105, 104), (103, 103)]
        result = replay(make_sessions(prices), support=D(100),
                        episode_start=EPOCH + timedelta(days=20),
                        baseline_shares=56, current_shares=56)
        self.assertEqual(result.state, "watching_recovery")
        self.assertEqual(len(result.fills), 1)

    def test_waiting_gap_resets_recovery_if_close_fails(self):
        result = self.execute([(99, 99), (98, 98), (96, 103), (104, 104),
                               (None, 100), (106, 107), (107, 108), (108, None)])
        self.assertEqual(result.fills[1].day, EPOCH + timedelta(days=27))

    def test_reentry_open_outside_20_session_window_not_used(self):
        result = self.execute([(99, 99), (98, 98)] + [(90, 95)] * 18
                              + [(110, 111), (113, 115), (116, None)])
        self.assertEqual(result.state, "research_window_complete")
        self.assertEqual(len(result.fills), 1)

    def test_day_20_open_remains_eligible(self):
        result = self.execute([(99, 99), (98, 98)] + [(90, 95)] * 17
                              + [(110, 111), (113, 115), (116, None)])
        self.assertEqual(result.state, "reentry_complete")

    def test_comparison_has_no_automatic_reentry(self):
        result = self.execute([(99, 99), (98, 98), (90, 105), (110, 110), (115, None)],
                              mode="54_no_reentry")
        self.assertEqual(result.target_residual_pct, 54)
        self.assertEqual(result.end_shares, 30)
        self.assertEqual(len(result.fills), 1)
        self.assertEqual(result.maximum_reentry_cash, 0)

    def test_already_below_target_no_forced_topup(self):
        result = self.execute([(99, 99), (98, 98), (90, 95)], current_shares=20)
        self.assertEqual(result.fills, ())
        self.assertEqual(result.end_shares, 20)
        self.assertEqual(result.maximum_reentry_cash, 0)


if __name__ == "__main__":
    unittest.main()
