import json
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from wallet_intel import paper, run, signals

NOW = datetime(2026, 12, 29, tzinfo=UTC)
T = int(NOW.timestamp())
FILL = {
    "proxy_wallet": "x",
    "transaction_hash": "tx",
    "event_slug": "event",
    "condition_id": "market",
    "token_id": "9",
    "price": 0.2,
    "size": 5000,
    "timestamp": T - 40,
    "side": "BUY",
}
IDEA = next(signals.build({("fresh", "9"): list(signals.pool_buys([FILL]))}, T))
M = {
    "active": True,
    "closed": False,
    "conditionId": "market",
    "acceptingOrders": True,
    "question": "Wins?",
    "outcomes": '["Away","Home"]',
    "clobTokenIds": '["8","9"]',
    "feesEnabled": True,
    "feeSchedule": {"rate": 0.05, "exponent": 1},
    "orderMinSize": 5,
}
BOOK = {
    "market": "market",
    "asset_id": "9",
    "timestamp": T * 1000,
    "asks": [{"price": 0.2, "size": 50}],
    "bids": [],
}


class Study(unittest.TestCase):
    def test_repeated_pages(self):
        page = {"pagination": {"has_more": True, "next_cursor": "abc"}, "data": [FILL]}
        with patch.object(signals, "get", return_value=page):
            self.assertEqual(signals.recent(T), ([FILL], True))

    def test_sold_or_opposite(self):
        for change in [{"side": "SELL"}, {"token_id": "8"}]:
            self.assertFalse(list(signals.pool_buys([FILL, {**FILL, **change}])))

    def test_fresh(self):
        stats = {"data": {"join_date": T - 100, "trades": 1}}
        history = {
            "data": [dict(FILL, usdc_size=1000)],
            "pagination": {"has_more": False},
        }
        for expected in [1, 0]:
            with patch.object(signals, "get", side_effect=[stats, history]):
                self.assertEqual(
                    len(signals.classify("x", list(signals.pool_buys([FILL])), T)[1]),
                    expected,
                )
            history["data"].append(dict(FILL, usdc_size=10, token_id="8"))

    def test_group(self):
        group = next(iter(signals.pool_buys([FILL])))
        for cohort, n, label in [
            ("fresh", 5, "Fresh cluster"),
            ("established", 3, "Established consensus"),
            ("established", 1, "Established"),
        ]:
            g = {(cohort, "9"): [dict(group, proxy_wallet=str(i)) for i in range(n)]}
            self.assertEqual(next(signals.build(g, T))["signal"], label)
            self.assertFalse(list(signals.build(g, T + 601)))

    def test_profitable_requires_diversification(self):
        positions = [
            {
                "event_slug": str(i),
                "condition_id": i,
                "avg_price": 0.5,
                "total_size": 100,
                "total_pnl": 10,
                "status": "CLOSED",
                "last_event_at": T - (1 + 31 * (i % 3)) * 86400,
            }
            for i in range(101)
        ]
        self.assertTrue(signals.consistent(positions, "current", T))
        positions[0]["total_pnl"] = 5000
        for p in positions[1:]:
            p["total_pnl"] = -1
        self.assertFalse(signals.consistent(positions, "current", T))

    def test_quote(self):
        for change, status in [
            ({"asks": [{"price": 0.2, "size": 49}]}, "pass_depth"),
            ({"asks": [{"price": 0.23, "size": 100}]}, "pass_price"),
            ({"market": "another"}, "pass_unavailable"),
            ({"timestamp": (T - 62) * 1000}, "pass_unavailable"),
            ({"bids": [{"price": 0.22, "size": 1}]}, "pass_unavailable"),
        ]:
            self.assertEqual(
                paper.evaluate(IDEA, M, dict(BOOK, **change), NOW, True)["status"],
                status,
            )
        row = paper.evaluate(IDEA, M, BOOK, NOW, True)
        self.assertEqual(
            (row["shares"], row["fee"], row["outcome"], row["notice"]),
            (50, 0.4, "Home", "queued"),
        )
        self.assertIn("20.00¢", paper.card(row))

    def test_token_settlement(self):
        for values, expected in [
            ("[1,0]", -10.4),
            ("[0,1]", 39.6),
            ("[0.5,0.5]", 14.6),
        ]:
            row = paper.evaluate(IDEA, M, BOOK, NOW, True)
            market = dict(
                M, closed=True, outcomePrices=values, resolutionStatus="resolved"
            )
            with patch.object(paper, "metadata", return_value={"market": market}):
                paper.settle([row], NOW)
            self.assertEqual(row["pnl"], expected)
            self.assertIsNone(
                paper.final_value(dict(market, resolutionStatus="disputed"), "9")
            )

    def test_event_dedup(self):
        with (
            patch.object(paper.time, "sleep"),
            patch.object(paper, "metadata", return_value={}),
            patch.object(paper, "books", return_value={}),
        ):
            rows = []
            for _ in range(2):
                paper.enter(
                    rows, [IDEA, IDEA], False, datetime.now(UTC) + timedelta(days=1)
                )
            self.assertEqual(len(rows), 1)

    def test_lifecycle(self):
        with (
            tempfile.TemporaryDirectory() as root,
            patch.object(
                signals, "discover", return_value=([], {"screened": 0})
            ) as scan,
            patch("scanner.telegram") as telegram,
            patch("builtins.print"),
        ):
            path = Path(root)
            for _ in range(2):
                run.run(path, "queue")
                run.run(path, "deliver")
            self.assertEqual(telegram.call_count, 1)
            f = path / "state.json"
            data = json.loads(f.read_text())
            data["stop"] = (datetime.now(UTC) - timedelta(days=1)).isoformat()
            f.write_text(json.dumps(data))
            run.run(path, "queue")
            self.assertEqual(scan.call_count, 2)
            self.assertTrue(json.loads(f.read_text())["final"])

    def test_delayed_price(self):
        now = datetime.now(UTC)
        r = paper.evaluate(IDEA, M, BOOK, NOW, True)
        r["notice"] = (now - timedelta(seconds=100)).isoformat()
        late = dict(
            BOOK,
            timestamp=int(now.timestamp() * 1000),
            asks=[{"price": 0.21, "size": 100}],
        )
        with (
            patch.object(paper, "metadata", return_value={"market": M}),
            patch.object(paper, "books", return_value={"9": late}),
        ):
            paper.follow_up([r], now)
        self.assertEqual(
            (r["ask"], r["later_ask"], r["later_status"]), (0.2, 0.21, "filled")
        )
        with patch.object(
            paper,
            "metadata",
            return_value={
                "market": dict(
                    M, closed=True, resolutionStatus="resolved", outcomePrices="[0,1]"
                )
            },
        ):
            paper.settle([r], now)
        self.assertGreater(r["pnl"], r["later_pnl"])
        self.assertIn("1/1 still fillable", run.recap([r], {}))

    def test_missed_scan(self):
        r = paper.evaluate(IDEA, M, BOOK, NOW, True)
        r["notice"] = (NOW - timedelta(minutes=16)).isoformat()
        paper.follow_up([r], NOW)
        self.assertEqual(r["later_status"], "missed")
