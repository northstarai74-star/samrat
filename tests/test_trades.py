import json
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "agent"))
import server  # noqa: E402
import trades  # noqa: E402

CONFIG = {"positions": [{"symbol": "AAPL", "qty": 0, "avg_usd": 0, "invested_inr": 0}]}


def trade(side, qty, price, amount):
    return {"date": "2026-01-02", "side": side, "symbol": "AAPL", "qty": qty,
            "price_usd": price, "amount_inr": amount}


class ApplyTests(unittest.TestCase):
    def test_average_and_partial_sell(self):
        c, booked = trades.apply(CONFIG, [trade("buy", 1, 100, 9000), trade("buy", 1, 200, 18000),
                                          trade("sell", 1, 180, 16000)])
        p = c["positions"][0]
        self.assertEqual((p["qty"], p["avg_usd"], p["invested_inr"], booked), (1, 150, 13500, 2500))
        self.assertEqual(CONFIG["positions"][0]["qty"], 0)

    def test_oversell(self):
        with self.assertRaises(ValueError):
            trades.apply(CONFIG, [trade("sell", 1, 100, 9000)])

    def test_validate_rejects_bad_numbers(self):
        for qty in (0, -1, "nan", "", None):
            with self.assertRaises(ValueError):
                trades.validate(trade("buy", qty, 100, 9000), ["AAPL"])


class ServerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / "portfolio.json").write_text(json.dumps(CONFIG))
        self.path = root / "data" / "trades.json"
        self.httpd = server.make(0, root, root / "portfolio.json", self.path,
                                 threading.Lock(), lambda: None)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}"

    def status(self, path, body=None, **headers):
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(self.base + path, data, headers)
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            with opener.open(req) as r:
                return r.status
        except urllib.error.HTTPError as e:
            return e.code

    def test_add_reject_undo(self):
        ok = {"Content-Type": "application/json"}
        self.assertEqual(self.status("/trade", trade("buy", 1, 100, 9000), **ok), 200)
        self.assertEqual(self.status("/trade", trade("sell", 2, 100, 9000), **ok), 400)
        self.assertEqual(len(trades.load(self.path)), 1)
        self.assertEqual(self.status("/undo", {}, **ok), 200)
        self.assertEqual(trades.load(self.path), [])

    def test_blocks_other_sites_and_other_files(self):
        t = trade("buy", 1, 100, 9000)
        self.assertEqual(self.status("/trade", t, **{"Content-Type": "text/plain"}), 403)
        self.assertEqual(self.status("/trade", t, **{"Content-Type": "application/json",
                                                     "Origin": "https://example.com"}), 403)
        self.assertEqual(self.status("/portfolio.json"), 404)


if __name__ == "__main__":
    unittest.main()
