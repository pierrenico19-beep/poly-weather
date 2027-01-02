import json
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from wallet_intel import categories, paper, run, signals

NOW = datetime(2026, 12, 29, tzinfo=UTC)
T = int(NOW.timestamp())
FILL = {
    "proxy_wallet": "x",
    "transaction_hash": "tx",
    "event_slug": "event",
    "condition_id": "market",
    "token_id": "9",
    "category": "Politics",
    "price": 0.2,
    "size": 5000,
    "timestamp": T - 40,
    "side": "BUY",
}
IDEA = next(signals.build({("established", "9"): list(signals.pool_buys([FILL]))}, T))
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


def history_rows(n=110):
    return [
        {
            "event_slug": f"prior-{i}",
            "condition_id": f"market-{i}",
            "token_id": str(i),
            "avg_price": 0.5,
            "total_size": 200,
            "total_pnl": 15,
            "status": "CLOSED",
            "last_event_at": T - (1 + 31 * (i % 3)) * 86400,
        }
        for i in range(n)
    ]


def page(rows):
    return {"data": rows, "pagination": {"has_more": False}}


class Routing(unittest.TestCase):
    def test_loss_in_joint_history(self):
        old = history_rows()
        loss = dict(
            old[0],
            event_slug="unclaimed",
            condition_id="lost",
            token_id="loss",
            status="REDEEMABLE",
            current_price=0,
            redeemable=True,
            total_pnl=-1200,
            total_size=2400,
        )
        win = dict(
            loss,
            condition_id="won",
            token_id="win",
            current_price=1,
            total_pnl=15,
            total_size=30,
        )
        with patch.object(
            signals, "get", side_effect=[page(old), page([loss, loss, win])]
        ) as api:
            entries = signals.history("public")
        self.assertEqual(
            [c.kwargs["status"] for c in api.call_args_list], ["CLOSED", "REDEEMABLE"]
        )
        self.assertEqual(len(entries), 112)
        self.assertTrue(signals.consistent(old, "target", T))
        self.assertFalse(signals.consistent(entries, "target", T))
        self.assertEqual(signals.metrics(entries)["ex_best"], 450)
        self.assertEqual(len(signals.sample(entries, "unclaimed", T)), 110)
        self.assertFalse(signals.sample(entries, "target", T - 100 * 86400))

    def test_combined_history_is_newest_first(self):
        past = history_rows(5)
        recent = dict(
            past[4],
            token_id="new",
            status="REDEEMABLE",
            current_price=0,
            redeemable=True,
            last_event_at=T - 1,
        )
        with (
            patch.object(signals, "HISTORY_LIMIT", 5),
            patch.object(signals, "get", side_effect=[page(past), page([recent])]),
        ):
            positions = signals.history("x")
        self.assertEqual(len(positions), 5)
        self.assertEqual(positions[0], recent)

    def test_partial_or_conflicting_history(self):
        old = history_rows(1)
        with (
            patch.object(signals, "get", side_effect=[page(old), OSError()]),
            self.assertRaises(OSError),
        ):
            signals.history("x")
        with (
            patch.object(
                signals,
                "get",
                side_effect=[
                    page(old),
                    page(
                        [
                            dict(
                                old[0],
                                status="REDEEMABLE",
                                current_price=0,
                                redeemable=True,
                            )
                        ]
                    ),
                ],
            ),
            self.assertRaises(ValueError),
        ):
            signals.history("x")

    def test_category_uses_distinct_events_and_excludes_best(self):
        rows = history_rows()
        labels = {
            r["event_slug"]: ("Politics" if i < 10 else "Sports")
            for i, r in enumerate(rows)
        }
        self.assertTrue(signals.specialist(rows, FILL, labels))
        self.assertFalse(
            signals.specialist(rows, dict(FILL, category="Awards"), labels)
        )
        self.assertFalse(
            signals.specialist(rows, dict(FILL, event_slug="prior-1"), labels)
        )
        self.assertFalse(
            signals.specialist(rows, FILL, {**labels, "prior-0": "Unknown"})
        )
        rows[0]["total_pnl"] = 300
        for r in rows[1:10]:
            r["total_pnl"] = -10
        self.assertTrue(signals.consistent(rows, "event", T))
        self.assertFalse(signals.specialist(rows, FILL, labels))

    def test_passing_specialist_and_rejected_non_specialist(self):
        positions = history_rows()
        account = {
            "data": {
                "join_date": T - 500 * 86400,
                "trades": 500,
                "all_time_pnl": {"position_pnl": 30000, "realized_market_pnl": 30000},
            }
        }
        labels = {r["event_slug"]: "Politics" for r in positions}
        trade = dict(FILL, cash=1500)
        with (
            patch.object(
                signals, "get", side_effect=[account, page(positions), page([])]
            ),
            patch.object(categories, "lookup", return_value=labels),
        ):
            kind, approved = signals.classify(
                "x", [trade, dict(trade, category="Corporate")], T
            )
        self.assertEqual((kind, approved), ("established", [trade]))

    def test_tags_and_priority(self):
        for slug, tags, category in [
            ("abc", ["Politics", "Sports"], "Sports"),
            ("xyz", ["esports", "sports"], "Esports"),
            ("epl-mun-sun-2026-12-30", [], "Sports"),
            ("cs2-a-b", [], "Esports"),
            ("will-china-act-2027-01-01", ["politics", "geopolitics"], "Geopolitics"),
            ("election", ["politics"], "Politics"),
            ("will-x-acquire-y", ["business"], "Corporate"),
            ("film", ["oscars"], "Awards"),
            ("untagged", [], "Unknown"),
        ]:
            self.assertEqual(
                categories.category(
                    {"slug": slug, "tags": [{"slug": t} for t in tags]}
                ),
                category,
            )
        with patch.object(categories, "get", side_effect=OSError()):
            self.assertEqual(
                categories.lookup(["epl-x", "untagged"]),
                {"epl-x": "Sports", "untagged": "Unknown"},
            )

    def test_telegram_excludes_sports_and_unverified_records(self):
        created = datetime.now(UTC).isoformat()
        row = paper.evaluate(IDEA, M, BOOK, NOW, True)
        row["checked_at"] = created
        rows = [row] + [
            dict(row, event="mute-" + str(i), category=c)
            for i, c in enumerate(["Sports", "Esports", "Unknown"])
        ]
        rows += [
            dict(row, event="epl-mute", category="Awards"),
            dict(row, event="mute-old", rules="legacy"),
            dict(row, event="mute-fresh", signal="Fresh concentration"),
        ]
        with (
            tempfile.TemporaryDirectory() as root,
            patch("scanner.telegram") as send,
            patch.object(run.time, "sleep"),
        ):
            path = Path(root)
            run.save(path, rows, {"start": "x", "stop": "y", "day": "z"})
            run.deliver(
                path, rows, {"start": "x", "stop": "y", "day": "z", "pending": "Weekly"}
            )
            self.assertEqual(send.call_count, 2)
            self.assertIn("Politics", send.call_args_list[0].args[0])
            self.assertNotIn(b"mute", send.call_args_list[1].args[1][1])
            self.assertIn("mute-old", (path / "ledger.csv").read_text())
            self.assertTrue(all(r["notice"] == "silent" for r in rows[1:]))

    def test_silent_paper_still_settles(self):
        for change in [
            {"category": "Sports"},
            {"category": "Esports"},
            {"signal": "Fresh cluster"},
        ]:
            r = paper.evaluate(dict(IDEA, **change), M, BOOK, NOW, True)
            self.assertEqual((r["status"], r["notice"]), ("open", "silent"))
            paper.follow_up([r], NOW)
            with patch.object(
                paper,
                "metadata",
                return_value={
                    "market": dict(
                        M,
                        closed=True,
                        resolutionStatus="resolved",
                        outcomePrices="[0,1]",
                    )
                },
            ):
                paper.settle([r], NOW)
            self.assertEqual(r["pnl"], 39.6)
        self.assertEqual(
            paper.evaluate(
                IDEA, dict(M, sportsMarketType="moneyline"), BOOK, NOW, True
            )["notice"],
            "silent",
        )

    def test_prioritize_at_profile_cap(self):
        trades = [
            dict(FILL, event_slug="game", timestamp=T - 1),
            dict(FILL, event_slug="war", proxy_wallet="y", token_id="10"),
        ]
        with (
            patch.object(signals, "recent", return_value=(trades, False)),
            patch.object(signals, "time", return_value=T),
            patch.object(signals, "MAX_USERS", 1),
            patch.object(
                categories,
                "lookup",
                return_value={"game": "Sports", "war": "Geopolitics"},
            ),
            patch.object(signals, "classify", return_value=("other", [])) as classify,
        ):
            signals.discover()
            self.assertEqual(classify.call_args.args[0], "y")


class WiderScreen(unittest.TestCase):
    def test_more_than_one_hundred_and_expired_round(self):
        trades = [
            dict(FILL, proxy_wallet=str(i), transaction_hash=str(i)) for i in range(126)
        ]
        trades.append(dict(FILL, proxy_wallet="expired", event_slug=f"btc-updown-5m-{T-300}"))
        with (
            patch.object(signals, "recent", return_value=(trades, False)),
            patch.object(signals, "time", return_value=T),
            patch.object(categories, "lookup", return_value={"event": "Politics"}),
            patch.object(signals, "classify", return_value=("other", [])) as classify,
        ):
            _, counts = signals.discover()
        self.assertEqual(counts["screened"], 126)
        self.assertEqual(counts["expired_groups"], 1)
        self.assertEqual(classify.call_count, 126)
        self.assertFalse(signals.expired_round(f"btc-updown-15m-{T-300}", T))

    def test_frozen_events_do_not_use_slots(self):
        with (patch.object(signals, "recent", return_value=([FILL], False)),
              patch.object(signals, "time", return_value=T),
              patch.object(signals, "classify") as classify):
            ideas, counts = signals.discover({"event"})
        self.assertEqual(ideas, [])
        self.assertEqual(counts["recorded_groups"], 1)
        classify.assert_not_called()

    def test_pages_and_incomplete_window(self):
        pages = [
            {"data": [dict(FILL, transaction_hash=str(i))],
             "pagination": {"has_more": i < 7, "next_cursor": str(i)}}
            for i in range(8)
        ]
        with patch.object(signals, "get", side_effect=pages):
            trades, truncated = signals.recent(T)
        self.assertFalse(truncated)
        self.assertEqual(len(trades), 8)
        with (
            patch.object(signals, "recent", return_value=(trades, True)),
            patch.object(signals, "classify") as classify,
        ):
            ideas, counts = signals.discover()
            classify.assert_not_called()
        self.assertEqual(ideas, [])
        self.assertEqual(counts["window_truncated"], 1)

    def test_budget_stop_and_rate_limit(self):
        from urllib.error import HTTPError
        from wallet_intel import reads
        with reads.budget(0):
            with self.assertRaises(TimeoutError):
                reads.get("https://example.invalid")
        with reads.budget(10), patch("urllib.request.urlopen",
                                     side_effect=HTTPError("url", 429, "", {}, None)) as req:
            with self.assertRaises(HTTPError):
                reads.get("https://example.invalid")
            with self.assertRaises(TimeoutError):
                reads.get("https://example.invalid")
            req.assert_called_once()
        self.assertFalse(reads.exhausted())

    def test_topic_limit_counts_prior_positions_then_releases(self):
        from wallet_intel import exposure
        old = [dict(IDEA, rules="v2", status="open", event=slug, shares="10", ask=".8", fee="0")
               for slug in ("will-the-iranian-regime-fall", "israel-x-iran-ceasefire")]
        proposal = paper.evaluate(dict(IDEA, event="next-us-iran-meeting"), M, BOOK, NOW, True)
        blocked = proposal.copy()
        exposure.apply(blocked, old)
        self.assertEqual(blocked["status"], "pass_exposure")
        self.assertEqual(blocked["blocked_by"], "Iran")
        self.assertEqual((blocked["notice"], blocked["shares"], blocked["fee"]), ("", "", ""))
        self.assertIn("Iran · 2 open", exposure.report(old + [blocked]))
        old[0]["status"] = "settled"
        exposure.apply(proposal, old)
        self.assertEqual((proposal["status"], proposal["notice"]), ("open", "queued"))
        self.assertEqual(exposure.topics(dict(proposal, event="will-trump-be-impeached")), ["Trump removal"])
        self.assertEqual(exposure.topics(dict(proposal, category="Sports")), [])

    def test_same_pass_cap_and_results_by_version(self):
        rows = []
        ideas = [dict(IDEA, event=f"iran-{i}", condition=str(i), token=str(i),
                      source_time=int(datetime.now(UTC).timestamp()) - 40) for i in range(3)]
        meta = {str(i): dict(M, conditionId=str(i), clobTokenIds=json.dumps(["8", str(i)]))
                for i in range(3)}
        quotes = {str(i): dict(BOOK, market=str(i), asset_id=str(i),
                               timestamp=int(datetime.now(UTC).timestamp()) * 1000)
                  for i in range(3)}
        with (patch.object(paper.time, "sleep"), patch.object(paper, "metadata", return_value=meta),
              patch.object(paper, "books", return_value=quotes)):
            paper.enter(rows, ideas, True, datetime.now(UTC) + timedelta(days=1))
        self.assertEqual([r["status"] for r in rows], ["open", "open", "pass_exposure"])
        self.assertEqual(sum(r["notice"] == "queued" for r in rows), 2)
        self.assertIn("2 open · 1 skipped", run.comparison(rows))
        self.assertIn("V2 · corrected history", run.comparison(rows))
