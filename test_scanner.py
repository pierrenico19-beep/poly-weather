import json
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

import markets as m
import public
import research
import scanner as s
import weather as w


class Checks(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 29, 22, tzinfo=UTC)
        self.market = {
            "conditionId": "cid",
            "groupItemTitle": "60°F to 61°F",
            "feeSchedule": {"exponent": 1, "rate": 0.01},
            "active": True,
            "closed": False,
            "enableOrderBook": True,
            "acceptingOrders": True,
            "outcomes": '["No","Yes"]',
            "clobTokenIds": '["N","Y"]',
            "slug": "bucket",
        }
        self.event = {
            "id": "1",
            "title": "Highest temperature in NYC on December 29?",
            "slug": "highest-temperature-in-nyc-on-december-29-2026",
            "description": "routine METAR",
            "resolutionSource": w.AWC + "?ids=KLGA",
            "markets": [self.market],
        }
        self.book = {
            "market": "cid",
            "timestamp": self.now.timestamp() * 1000,
            "min_order_size": "5",
            "asks": [
                {"price": 0.81, "size": 500},
                {"price": 0.8, "size": 8},
                {"price": 0.80, "size": 4},
            ],
        }
        self.obs = w.Weather([1, 5], [6, 4], [2, 1], self.now)

    def entry(self):
        return s.candidate(
            self.event,
            self.market,
            self.book,
            m.location(self.event, self.now, 16),
            self.obs,
            s.Config(),
            self.now,
        )

    def test_range_and_units(self):
        self.assertEqual(w.bounds("-3°F to -2°F"), (-3.5, -1.5, "F"))
        self.assertEqual(w.bounds("−5°C"), (-5.5, -4.5, "C"))
        with self.assertRaises(ValueError):
            w.bounds("3°C or lower?")

    def test_already_crossed(self):
        self.assertEqual(
            w.locked("1°C or below", True, self.obs, 2)["reason"], "crossed"
        )
        self.assertEqual(
            w.locked("4°C or higher", False, self.obs, 2)["reason"], "crossed"
        )
        self.assertIsNone(w.locked("3°C", False, self.obs, 2))
        self.assertIsNone(w.locked("37°F", True, self.obs, 2))

    def test_remaining_forecast(self):
        self.assertEqual(
            w.locked("9°C or higher", True, self.obs, 2)["reason"], "forecast"
        )
        self.assertEqual(
            w.locked("-2°C or below", False, self.obs, 2)["reason"], "forecast"
        )
        self.assertIsNone(w.locked("8°C", True, self.obs, 2))
        self.obs.remaining.append(12)
        self.assertIsNone(w.locked("9°C or higher", True, self.obs, 2))
        self.obs.remaining.append(-6)
        self.assertIsNone(w.locked("-2°C or below", False, self.obs, 2))

    def test_station(self):
        self.assertIsNone(w.routine_temp({"rawOb": "SPECI KLGA 18/10"}))
        self.assertEqual(
            w.routine_temp({"rawOb": "METAR KLGA M03/M11 RMK T10261110"}), -2.6
        )
        self.assertEqual(w.routine_temp({"rawOb": "KLGA M03/M11"}), -3)
        with self.assertRaises(ValueError):
            w.observed([], self.now)

    def test_missing_coverage(self):
        rows = [
            {
                "obsTime": self.now.timestamp(),
                "receiptTime": "1",
                "rawOb": "METAR KLGA 10/08",
            }
        ]
        with self.assertRaises(ValueError):
            w.observed(rows, self.now)
        with self.assertRaises(KeyError):
            w.combine(
                ([8], self.now, 0, 0), {"time": [], "temperature_2m": []}, self.now
            )

    def test_dst(self):
        local = datetime(2026, 11, 1, 20, tzinfo=ZoneInfo("America/New_York"))
        start = local.replace(hour=0).timestamp()
        series = {
            "time": [start + 3600 * i for i in range(26)],
            "temperature_2m": [1] * 26,
        }
        data = w.combine(([1], local, 0, 0), series, local)
        self.assertEqual(len(data.model_day), 22)
        self.assertEqual(len(data.remaining), 5)

    def test_local(self):
        self.assertIsNone(m.location(self.event, self.now - timedelta(hours=2), 16))
        self.assertIsNone(m.location(self.event, self.now + timedelta(hours=8), 16))
        self.assertEqual(m.location(self.event, self.now, 16)[0], "KLGA")
        self.event["resolutionSource"] = "https://example.org"
        with self.assertRaises(ValueError):
            m.location(self.event, self.now, 16)

    def test_discovery_cursor(self):
        with patch(
            "markets.get",
            side_effect=[
                {"events": [self.event], "next_cursor": "a"},
                {"events": [self.event]},
            ],
        ) as mock:
            self.assertEqual(m.discover(), [self.event])
            self.assertEqual(mock.call_args.kwargs["after_cursor"], "a")
        self.assertEqual(next(m.tokens([self.event]))[0], "N")

    def test_book_and_card(self):
        row = self.entry()
        self.assertEqual(float(row["depth"]), 12)
        self.assertAlmostEqual(float(row["fee"]), 0.016)
        for field in [
            "80.16%",
            "NO 80.0¢",
            "KLGA",
            "59.5°F",
            "resolution 7.0",
            "12.00 shares",
        ]:
            self.assertIn(field, s.card(row))
        self.book["asks"].pop()
        self.assertIsNone(self.entry())

    def test_price_boundaries(self):
        for price in [0.74, 0.75, 0.83, 0.84]:
            self.book["asks"] = [{"price": price, "size": 10}]
            self.assertEqual(bool(self.entry()), price in [0.75, 0.83])
        self.book["timestamp"] -= 181000
        with self.assertRaises(ValueError):
            self.entry()

    def test_final_payout(self):
        for value in [0.0, 1.0, 0.5]:
            market = dict(
                self.market,
                closed=True,
                resolutionStatus="resolved",
                outcomePrices=json.dumps([value, 1 - value]),
            )
            row = self.entry()
            with patch("markets.get", return_value={"markets": [market]}) as api:
                m.settle([row], self.now, print)
                m.settle([row], self.now, print)
                api.assert_called_once()
            self.assertAlmostEqual(float(row["pnl"]), 10 * value - 8.016)
            self.assertIn("1 settled", s.summary([row], "2026-12-29", "ok"))
        market["resolutionStatus"] = "proposed"
        self.assertIsNone(m.payout(market))
        market.update(resolutionStatus="resolved", outcomePrices='["0.999","0.001"]')
        self.assertIsNone(m.payout(market))

    def test_outbox(self):
        with (
            tempfile.TemporaryDirectory() as d,
            patch("scanner.telegram") as send,
            patch("scanner.time.sleep"),
        ):
            path = Path(d)
            s.save(path, [self.entry()], {"pending": "daily"})
            send.side_effect = RuntimeError
            with self.assertRaises(RuntimeError):
                s.deliver(path, *s.load(path))
            send.side_effect = None
            s.deliver(path, *s.load(path))
            s.deliver(path, *s.load(path))
            self.assertEqual(send.call_count, 3)
            self.assertTrue(s.load(path)[0][0]["sent"])

    def test_scan_repeated(self):
        rows = []
        with (
            patch("scanner.datetime", wraps=datetime) as dt,
            patch("markets.discover", return_value=[self.event]),
            patch("markets.books", return_value={"N": self.book}),
            patch("markets.settle"),
            patch("weather.fetch", return_value={"KLGA": self.obs}),
        ):
            dt.now.return_value = self.now
            s.scan(rows, s.Config())
            s.scan(rows, s.Config())
        self.assertEqual(len(rows), 1)

    def test_read_only(self):
        with self.assertRaises(ValueError):
            public.get(public.CLOB + "/other", body=[])

    def test_research_unredeemed_loss(self):
        trade = {
            "condition_id": "cid",
            "side": "BUY",
            "timestamp": self.now.timestamp(),
            "price": 0.8,
            "size": 10,
            "event_slug": self.event["slug"],
            "title": "Example",
            "outcome": "No",
        }
        a = {
            "trades": [trade, dict(trade, side="SELL")],
            "closed": [],
            "opened": [
                {"condition_id": "cid", "status": "REDEEMABLE", "total_pnl": -8}
            ],
            "payouts": {"cid": {"No": 0}},
        }
        cohorts, _, d, _ = research.analyze(a)
        self.assertEqual(d[17], 1)
        self.assertEqual(cohorts["All"][0]["pnl"], -8)


if __name__ == "__main__":
    unittest.main()
