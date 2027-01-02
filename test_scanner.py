import json
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from zoneinfo import ZoneInfo

import markets as m
import performance
import public
import reporting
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
        self.market["description"] = (
            "highest temperature routine METAR (KLGA) SPECI nearest whole degree"
        )
        self.event = {
            "id": "1",
            "title": "Highest temperature in NYC on December 29?",
            "slug": "highest-temperature-in-nyc-on-december-29-2026",
            "description": self.market["description"],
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
        self.obs = w.Weather(
            [1, 1, 5, 5], self.now, {k: w.Projection([6, 4], [2, 1], 0.0) for k in w.MODELS}
        )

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

    def test_tel_aviv_spike_and_recovery(self):
        # Jan 2, LLBG. The isolated 29 C reading must not eliminate 21 C.
        obs = w.Weather([21, 20, 20, 29, 18], self.now, self.obs.models)
        audit = {}
        for _ in range(2):
            self.assertIsNone(w.locked("21°C", True, obs, 2, audit=audit))
        self.assertEqual(audit["weather"], "needs_second_report")
        obs.observed.append(23.5)
        self.assertEqual(w.locked("21°C", True, obs, 2)["reason"], "crossed")
        obs.observed[:] = [4, -8, 5]
        self.assertIsNone(w.locked("32°F to 33°F", False, obs, 2))
        obs.observed.append(-3)
        self.assertEqual(w.locked("32°F to 33°F", False, obs, 2)["reason"], "crossed")

    def test_corrections_specials_and_repeated_timestamps_do_not_confirm(self):
        now = self.now.replace(hour=1)
        def row(offset, temp, receipt):
            return dict(obsTime=now.timestamp() + offset, receiptTime=receipt,
                        rawOb=f"METAR LLBG {temp}/10", lat=0, lon=0)
        rows = [row(-1800, 20, "1"), row(0, 29, "2"), row(0, 29, "3"),
                dict(row(-900, 28, "4"), metarType="SPECI")]
        self.assertEqual(w.observed(rows, now)[0], [20, 29])
        rows.append(row(0, 19, "5"))
        self.assertEqual(w.observed(rows, now)[0], [20, 19])

    def test_audit_records_rejection_and_confirmation_quotes(self):
        import csv
        details = {}
        worse = dict(self.book, asks=[{"price": 0.81, "size": 20}])
        with (
            patch("scanner.time.sleep"),
            patch("scanner.datetime", wraps=datetime) as dt,
            patch("markets.discover", return_value=[self.event]),
            patch("markets.books", side_effect=[{"N": self.book}, {"N": worse}]),
            patch("markets.settle"),
            patch("weather.fetch", return_value={"KLGA": self.obs}),
        ):
            dt.now.return_value = self.now
            s.scan([], s.Config(), report=details)
        with tempfile.TemporaryDirectory() as d:
            for _ in range(2):
                performance.save_decisions(Path(d), details["decisions"], self.now.date())
            with (Path(d) / "weather-decisions/2026-12-29.csv").open() as stream:
                data = list(csv.DictReader(stream))
            self.assertEqual(len(data), 2)
            self.assertEqual(data[0]["decision"], "price_worsened")
            self.assertEqual((data[0]["ask"], data[0]["second_ask"]), ("0.8", "0.81"))
        audit = {}
        loc = m.location(self.event, self.now, 16)
        for price, size, why in [(0.92, 40, "price"), (0.82, 2, "depth_or_minimum")]:
            book = dict(self.book, asks=[dict(price=price, size=size)])
            self.assertIsNone(s.candidate(self.event, self.market, book, loc, self.obs,
                                          s.Config(), self.now, audit))
            self.assertEqual(audit["decision"], why)
            self.assertEqual(audit["weather"], "forecast")

    def test_remaining_forecast(self):
        self.assertEqual(
            w.locked("9°C or higher", True, self.obs, 2)["reason"], "forecast"
        )
        self.assertEqual(
            w.locked("-2°C or below", False, self.obs, 2)["reason"], "forecast"
        )
        self.assertIsNone(w.locked("8°C", True, self.obs, 2))
        self.obs.models["MF"].remaining.append(12)
        self.assertIsNone(w.locked("9°C or higher", True, self.obs, 2))
        self.obs.models["MF"].remaining.append(-6)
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
            **{"temperature_2m_" + name: [1] * 26 for name in w.MODELS.values()},
        }
        data = w.combine(([1], local, 0, 0), series, local)
        self.assertEqual(len(data.models["MF"].day), 22)
        self.assertEqual(len(data.models["MF"].remaining), 5)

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
            self.assertEqual(m.events_for("daily-temperature"), [self.event])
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
        for price in [0, 0.01, 0.69, 0.74, 0.75, 0.83, 0.84, 0.899, 0.90, 0.91]:
            self.book["asks"] = [{"price": price, "size": 10}]
            self.assertEqual(bool(self.entry()), 0 < price < 0.9)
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
            patch("scanner.time.sleep"),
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

    def test_forecast_batch_recovery(self):
        codes = [f"S{i}" for i in range(19)]
        obs = {c: ([1], self.now, i, -i) for i, c in enumerate(codes)}
        logs = []

        def request(url, **params):
            latitudes = params["latitude"].split(",")
            if len(latitudes) == 19:
                raise HTTPError(url, 503, "unavailable", {}, None)
            self.assertEqual(params["models"], ",".join(w.MODELS.values()))
            return [{"latitude": int(x)} for x in latitudes]

        with patch("weather.get", side_effect=request) as get:
            result = dict(w.forecast_batches(codes, obs, lambda *x: logs.append(x)))
        self.assertEqual(get.call_count, 3)
        self.assertEqual(logs[0][1], "HTTP 503")
        self.assertEqual([result[c]["latitude"] for c in codes], list(range(19)))

    def test_partial_forecast_does_not_shift_stations(self):
        obs = {"A": ([1], self.now, 1, 2), "B": ([2], self.now, 3, 4)}
        with patch("weather.get", side_effect=[[], OSError(), {"latitude": 3}]) as get:
            rows = list(w.forecast_batches(list(obs), obs, lambda *args: None))
        self.assertEqual(rows, [("B", {"latitude": 3})])
        self.assertEqual(get.call_count, 3)

    def test_no_split_on_rate_limit_or_denial(self):
        obs = {"A": ([1], self.now, 1, 2), "B": ([2], self.now, 3, 4)}
        for code in (401, 403, 429):
            error = HTTPError(w.OM, code, "unavailable", {}, None)
            with patch("weather.get", side_effect=error) as get:
                self.assertEqual(list(w.forecast_batches(list(obs), obs, lambda *a: None)), [])
                get.assert_called_once()

    def test_outage_cannot_produce_a_setup(self):
        rows = []
        with (
            patch("scanner.datetime", wraps=datetime) as dt,
            patch("markets.discover", return_value=[self.event]),
            patch("markets.books", return_value={"N": self.book}),
            patch("markets.settle"),
            patch("weather.fetch", return_value={}),
        ):
            dt.now.return_value = self.now
            with self.assertRaisesRegex(RuntimeError, "Missing entire feed"):
                s.scan(rows, s.Config())
        self.assertEqual(rows, [])

    def seeded_cache(self, count=1):
        stations = {f"S{i}": self.now for i in range(count)}
        obs = {c: ([4], self.now, i, -i) for i, c in enumerate(stations)}
        hourly = {"time": [int(self.now.replace(hour=0).timestamp()) + i * 3600
                           for i in range(25)]}
        hourly.update({"temperature_2m_" + m: [5] * 25 for m in w.MODELS.values()})
        models = [dict(latitude=i, longitude=-i, hourly=hourly) for i in range(count)]
        cache = {}
        with patch("weather.get", return_value=models):
            ready = w.forecasts(stations, obs, cache, self.fail)
        self.assertEqual(len(ready), count)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "forecast-cache.json"
            w.write_cache(path, cache)
            return w.read_cache(path)

    def test_rate_limit_uses_prior_models_with_new_measurements(self):
        cache = self.seeded_cache(17)
        later = self.now + timedelta(minutes=15)
        stations = {c: later for c in cache}
        obs = {f"S{i}": ([4, 9], later, i, -i) for i in range(17)}
        with patch("weather.get", side_effect=HTTPError(w.OM, 429, "", {}, None)) as get:
            result = w.forecasts(stations, obs, cache, lambda *a: None)
            get.assert_called_once()
            self.assertFalse(get.call_args.kwargs["retry_rate_limit"])
        self.assertEqual(len(result), 17)
        self.assertEqual(result["S0"].observed, [4, 9])
        self.assertEqual(result["S0"].models["GFS"].error, 4)
        self.assertEqual(cache["S0"]["at"], self.now.timestamp())

    def test_cache_cannot_replace_missing_observations(self):
        cache = self.seeded_cache()
        with patch("weather.get", return_value=[]) as get:
            self.assertEqual(w.fetch({"S0": self.now}, lambda *a: None, cache), {})
            get.assert_called_once()

    def test_cache_restrictions(self):
        later = self.now + timedelta(minutes=15)
        for change in ("expired", "future", "day", "coords", "missing", "bad"):
            with self.subTest(change=change):
                cache = self.seeded_cache()
                item = cache["S0"]
                if change == "expired":
                    item["at"] = int(later.timestamp()) - 1201
                elif change == "future":
                    item["at"] = int(later.timestamp()) + 1
                elif change == "day":
                    item["day"] = "2026-12-28"
                elif change == "coords":
                    item["coords"] = [1, 1]
                elif change == "missing":
                    del item["hourly"]["temperature_2m_ecmwf_ifs"]
                else:
                    cache["S0"] = "invalid"
                with patch("weather.get", side_effect=HTTPError(w.OM, 429, "", {}, None)):
                    result = w.forecasts({"S0": later}, {"S0": ([5], later, 0, 0)},
                                         cache, lambda *a: None)
                self.assertEqual(result, {})

    def test_duplicate_run_does_not_extend_cache_or_request_again(self):
        cache = self.seeded_cache()
        later = self.now + timedelta(minutes=3)
        with patch("weather.get") as get:
            f = w.forecasts({"S0": later}, {"S0": ([6], later, 0, 0)}, cache, self.fail)
            get.assert_not_called()
        self.assertEqual(f["S0"].cached_at, self.now.timestamp())

    def test_invalid_new_model_vetoes_cache(self):
        cache = self.seeded_cache()
        later = self.now + timedelta(minutes=15)
        with patch("weather.get", return_value=dict(latitude=0, longitude=0, hourly={})):
            f = w.forecasts({"S0": later}, {"S0": ([6], later, 0, 0)}, cache, lambda *a: None)
        self.assertEqual(f, {})

    def test_rate_limit_stops_later_batches_and_http_retries(self):
        obs = {str(i): ([1], self.now, 0, 0) for i in range(30)}
        with patch("urllib.request.urlopen", side_effect=HTTPError(w.OM, 429, "", {}, None)) as req:
            self.assertEqual(list(w.forecast_batches(list(obs), obs, lambda *a: None)), [])
            req.assert_called_once()

    def test_cached_card_and_expiry_at_confirmation(self):
        stamp = int(self.now.timestamp()) - 900
        self.obs = w.Weather([1, 5], self.now, self.obs.models, stamp)
        self.assertIn("Cached forecast from 21:45 UTC", s.card(self.entry()))
        self.obs = w.Weather([1, 5], self.now, self.obs.models, stamp - 301)
        self.assertIsNone(self.entry())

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

    def test_consensus_and_bias(self):
        # A dissenting forecast vetoes a high or low even when the raw spread is small.
        self.obs.models["ICON"] = w.Projection([6], [2, 7], 0.0)
        self.assertIsNone(w.locked("9°C", True, self.obs, 2, 10))
        self.obs.models["ICON"] = w.Projection([6], [1, 2], 5.0)
        self.assertIsNone(w.locked("9°C", True, self.obs, 2))
        self.obs.models["ICON"] = w.Projection([6], [1, 2], -3.0)
        self.assertIsNone(w.locked("-2°C", False, self.obs, 2))
        self.assertIsNotNone(w.locked("9°C", True, self.obs, 2))

    def test_disagreement_and_missing(self):
        self.obs.models["GFS"] = w.Projection([6], [4.1], 0.0)
        self.assertIsNone(w.locked("18°C", True, self.obs, 2))
        self.assertEqual(w.locked("1°C", True, self.obs, 2)["reason"], "crossed")
        self.assertIsNone(w.locked("1°C", True, self.obs, 2, provisional=True))
        del self.obs.models["GFS"]
        with self.assertRaises(ValueError):
            w.locked("18°C", True, self.obs, 2)

    def test_half_hour_bias(self):
        stamp = self.now - timedelta(minutes=30)
        times = [
            int(self.now.replace(hour=0).timestamp()) + i * 3600 for i in range(25)
        ]
        series = {
            "time": times,
            **{"temperature_2m_" + name: list(range(25)) for name in w.MODELS.values()},
        }
        obs = w.combine(([23], stamp, 0, 0), series, self.now)
        self.assertAlmostEqual(obs.models["MF"].error, 1.5)
        series["temperature_2m_gfs_seamless"][-1] = None
        with self.assertRaises(ValueError):
            w.combine(([23], stamp, 0, 0), series, self.now)

    def test_mismatched_rules(self):
        self.market["description"] = "A different station"
        with self.assertRaises(ValueError):
            self.entry()
        self.event["resolutionSource"] = w.AWC + "?ids=KJFK"
        with self.assertRaises(ValueError):
            m.location(self.event, self.now, 16)

    def test_confirmation_worse(self):
        rows = []
        worse = dict(self.book, asks=[{"price": 0.81, "size": 20}])
        with (
            patch("scanner.time.sleep"),
            patch("scanner.datetime", wraps=datetime) as dt,
            patch("markets.discover", return_value=[self.event]),
            patch(
                "markets.books", side_effect=[{"N": self.book}, {"N": worse}]
            ) as quotes,
            patch("markets.settle"),
            patch("weather.fetch", return_value={"KLGA": self.obs}),
        ):
            dt.now.return_value = self.now
            s.scan(rows, s.Config())
            self.assertEqual(quotes.call_count, 2)
        self.assertEqual(rows, [])

    def test_inverted_book(self):
        self.book["bids"] = [{"price": ".801", "size": "2"}]
        with self.assertRaises(ValueError):
            self.entry()

    def test_legacy_schema(self):
        with tempfile.TemporaryDirectory() as d:
            directory = Path(d)
            row = self.entry()
            (directory / "ledger.csv").write_text(
                ",".join(s.OLD_FIELDS)
                + "\n"
                + ",".join(row[k] for k in s.OLD_FIELDS)
                + "\n"
            )
            rows, state = s.load(directory)
            self.assertEqual(rows[0]["version"], "1")
            s.save(directory, rows, state)
            self.assertEqual(s.load(directory)[0], rows)

    def test_forecast_freeze_and_score(self):
        samples = {}
        loc = m.location(self.event, self.now, 16)
        for _ in range(2):
            performance.record(samples, self.event, loc, self.obs, self.now)
            self.obs.models["MF"].remaining.append(30)
        row = samples[self.event["slug"]]
        self.assertEqual(row["MF"], "2")
        market = dict(
            self.market,
            closed=True,
            resolutionStatus="resolved",
            outcomePrices='["0","1"]',
            groupItemTitle="40°F to 41°F",
        )
        final = dict(self.event, closed=True, markets=[market])
        with patch("markets.get", return_value=final) as fetch:
            performance.resolve(samples, self.now)
            fetch.assert_not_called()
            performance.resolve(samples, self.now + timedelta(hours=9))
            fetch.assert_called_once()
        self.assertTrue(performance.correct(row, "MF"))
        self.assertIsNone(performance.winner(dict(final, markets=[market, market])))
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)
            performance.save(path, [], samples, self.now.isoformat())
            self.assertEqual(samples, performance.load(path))
            self.assertIn("1/1 (100.0%)", (path / "trial.md").read_text())

    def test_trial_window(self):
        row = self.entry()
        row.update(pnl="1.984", payout="1", settled=self.now.isoformat())
        later = dict(row, entered=(self.now + timedelta(days=90)).isoformat())
        report = performance.report([row, later], {}, self.now.isoformat())
        self.assertIn("B · 75 to 83¢ | 0 | 1 | 1/1 (100.0%) | 80.16%", report)
        self.assertIn("B · Forecast · wins 1/1", s.summary([row], "2026-12-29", "ok"))
        self.assertEqual(performance.band(0.899), performance.BANDS[3])
        self.assertIn("FORECAST ONLY", s.card(row))
        self.assertIn("ECMWF", s.card(row))

    def test_discovery_union(self):
        other = dict(
            self.event, id="2", slug="lowest-temperature-in-nyc-on-december-29-2026"
        )

        def page(tag):
            if tag == "highest-temperature":
                raise OSError("unavailable")
            if tag == "weather":
                return [self.event, other]
            return [self.event]

        sources = {}
        with patch("markets.events_for", side_effect=page):
            items = m.discover(sources)
        self.assertEqual(len(items), 2)
        self.assertIsNone(sources["highest-temperature"])
        self.assertEqual(sources["weather"], 2)

    def test_new_station_lookup(self):
        event = dict(
            self.event, slug="highest-temperature-in-new-city-on-december-29-2026"
        )
        site = {"icaoId": "KLGA", "lat": 40.78, "lon": -73.88}
        zone = {"latitude": 40.78, "longitude": -73.88, "timezone": "America/New_York"}
        with patch("markets.get", side_effect=[[site], zone]):
            zones = m.timezones([event], print)
        self.assertEqual(zones["new-city"], "America/New_York")
        self.assertEqual(m.location(event, self.now, 16, zones)[0], "KLGA")
        self.market["eventStartTime"] = "2026-12-29T08:00:00Z"
        with self.assertRaises(ValueError):
            m.location(event, self.now, 16, zones)

    def test_all_books_before_filtering(self):
        tomorrow = dict(
            self.event, id="2", slug="highest-temperature-in-nyc-on-december-30-2026"
        )
        low = dict(
            self.event, id="3", slug="lowest-temperature-in-nyc-on-december-30-2026"
        )
        events = [self.event, tomorrow, low]
        summary, doc = performance.coverage(
            events,
            list(m.tokens(events)),
            {"N": self.book},
            m.ZONES,
            {"1": m.location(self.event, self.now, 16)},
            {"KLGA": self.obs},
            {"weather": 3},
            {},
            16,
        )
        self.assertIn("2 | 1 | 3/3 | In window", doc)
        self.assertIn("1 highs · 1 lows", summary)

    def test_new_weather_title(self):
        unknown = dict(self.event, slug="other-new-temperature-format")
        with patch("markets.get", return_value={"events": [unknown]}):
            self.assertEqual(m.events_for("weather"), [unknown])
        with self.assertRaises(ValueError):
            m.location(unknown, self.now, 16)

    def test_stale_refresh_and_confirm(self):
        for recovers in [True, False]:
            rows = []
            stale = {"N": dict(self.book, timestamp=0)}
            valid = {"N": self.book}
            with (
                patch("scanner.time.sleep"),
                patch("scanner.datetime", wraps=datetime) as dt,
                patch("markets.discover", return_value=[self.event]),
                patch(
                    "markets.books",
                    side_effect=[stale, valid if recovers else stale, valid],
                ),
                patch("markets.settle"),
                patch("weather.fetch", return_value={"KLGA": self.obs}),
            ):
                dt.now.return_value = self.now
                s.scan(rows, s.Config())
            self.assertEqual(len(rows), int(recovers))

    def test_period_distinguishes_entries_and_results(self):
        now = self.now
        end = now + timedelta(days=1)
        rows = [
            self.entry(),
            dict(
                self.entry(),
                entered=(now - timedelta(days=1)).isoformat(),
                settled=now.isoformat(),
                pnl="1.984",
                payout="1",
            ),
            dict(
                self.entry(),
                reason="crossed",
                settled=end.isoformat(),
                payout="0",
                pnl="-8.016",
            ),
            dict(self.entry(), settled=now.isoformat(), payout=".5", pnl="-3.016"),
            dict(self.entry(), entered=end.isoformat()),
        ]
        t = reporting.totals(rows, now, end)
        self.assertEqual((t["New setups"], t["A observed"], t["B forecast"]), (3, 1, 2))
        self.assertEqual(
            (t["Open at cutoff"], t["Settled"], t["Wins"], t["Losses"], t["Split"]),
            (2, 2, 1, 0, 1),
        )
        self.assertEqual(t["Realized net USD"], "-1.0320")
        self.assertEqual(t["Win rate"], "100.0%")

    def test_weekly_delivery_and_retry(self):
        state = {"trial_start": self.now.isoformat()}
        with tempfile.TemporaryDirectory() as temp, patch("scanner.telegram") as send:
            path = Path(temp)
            reporting.queue_week(state, self.now)
            send.side_effect = RuntimeError()
            with self.assertRaises(RuntimeError):
                s.deliver(path, [], state)
            initial = state["document"].copy()
            reporting.queue_week(state, self.now + timedelta(hours=1))
            self.assertEqual(initial, state["document"])
            send.side_effect = None
            s.deliver(path, [], state)
            self.assertIn("0 new paper bets", send.call_args.args[0])
            reporting.queue_week(state, self.now + timedelta(days=1))
            self.assertNotIn("document", state)
            monday = datetime(2027, 1, 4, tzinfo=UTC)
            reporting.queue_week(state, monday)
            s.deliver(path, [], state)
            name, payload = send.call_args.args[1]
            self.assertEqual(name, "paper-week-2026-12-28.csv")
            self.assertEqual(len(payload.decode("utf-8-sig").splitlines()), 9)
            self.assertIn(b"Before trial", payload)
            reporting.queue_week(state, monday + timedelta(hours=5))
            s.deliver(path, [], state)
            self.assertEqual(send.call_count, 3)
            self.assertEqual(s.load(path)[1]["week_start"], "2027-01-04")

    def test_document_request(self):
        from email.parser import BytesParser

        with (
            patch.dict("os.environ", TELEGRAM_BOT_TOKEN="mock", TELEGRAM_CHAT_ID="777"),
            patch("scanner.urllib.request.urlopen") as http,
        ):
            http.return_value.__enter__.return_value.read.return_value = b'{"ok":true}'
            s.telegram("Weekly", ("test.csv", b"test,data"))
            req = http.call_args.args[0]
            self.assertTrue(req.full_url.endswith("/sendDocument"))
            header = "Content-Type: " + req.get_header("Content-type") + "\r\n\r\n"
            msg = BytesParser().parsebytes(header.encode() + req.data)
            self.assertEqual(
                [p.get_payload(decode=True) for p in msg.get_payload()],
                [b"777", b"Weekly", b"test,data"],
            )


if __name__ == "__main__":
    unittest.main()
