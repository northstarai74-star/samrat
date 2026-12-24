import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "agent"))
import watch  # noqa: E402

RULES = {"stop_loss_pct": 12, "take_profit_pct": 30, "trailing_from_high_pct": 15,
         "dip_buy_from_high_pct": 10, "big_daily_move_pct": 5}


def kinds(price, prev=None, high=None, qty=1, avg=100, invested=0):
    pos = {"symbol": "X", "qty": qty, "avg_usd": avg, "invested_inr": invested}
    quote = {"price": price, "prev_close": prev or price, "high": high or price}
    return [k for k, _ in watch.signals(pos, quote, RULES, budget_inr=10000)]


class SignalTests(unittest.TestCase):
    def test_quiet(self):
        self.assertEqual(kinds(101), [])

    def test_stop_loss_suppresses_dip_buy(self):
        self.assertEqual(kinds(85, high=120), ["SELL"])

    def test_take_profit(self):
        self.assertEqual(kinds(131), ["SELL"])

    def test_dip_buy_when_not_held(self):
        self.assertEqual(kinds(89, high=100, qty=0, avg=0), ["BUY"])

    def test_no_buy_when_budget_used(self):
        self.assertEqual(kinds(89, high=100, qty=0, avg=0, invested=10000), [])

    def test_big_move(self):
        self.assertEqual(kinds(106, prev=100), ["WATCH"])

    def test_parse_chart(self):
        q = watch.parse_chart({"chart": {"result": [{"meta": {"regularMarketPrice": 108},
            "indicators": {"quote": [{"close": [100, None, 110, 108], "high": [105, None, 115, 109]}]}}]}})
        self.assertEqual((q["price"], q["prev_close"], q["high"]), (108, 110, 115))


if __name__ == "__main__":
    unittest.main()
