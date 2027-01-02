"""Forward-only, first signal per event. Only the displayed ask can be filled."""

import json
import math
import re
import time
from datetime import UTC, datetime

from markets import books, fee, quote
from public import GAMMA, get
from wallet_intel import categories, exposure
from wallet_intel.signals import ERRORS, MAX_AGE

STAKE = 10
DELAY = 20
LABELS = [
    "Fresh concentration",
    "Fresh cluster",
    "Established",
    "Established consensus",
]
FIELDS = [
    "signal",
    "event",
    "condition",
    "token",
    "wallets",
    "source_usd",
    "source_price",
    "source_time",
    "checked_at",
    "lag_s",
    "question",
    "outcome",
    "status",
    "ask",
    "depth",
    "shares",
    "fee",
    "payout",
    "pnl",
    "settled_at",
    "notice",
    "later_status",
    "later_seconds",
    "later_ask",
    "later_shares",
    "later_fee",
    "later_pnl",
    "category",
    "rules",
    "topics",
    "blocked_by",
]


def safe(s):
    text = " ".join(str(s).split())[:220]
    return "'" + text if text.startswith(("=", "+", "-", "@")) else text


def metadata(rows, closed):
    ids = list(dict.fromkeys(r["condition"] for r in rows))
    markets = {}
    for i in range(0, len(ids), 35):
        chunk = ids[i : i + 35]
        for m in get(
            GAMMA + "/markets/keyset",
            condition_ids=chunk,
            closed=str(closed).lower(),
            limit=len(chunk),
        )["markets"]:
            if m["conditionId"] in chunk:
                markets[m["conditionId"]] = m
    return markets


def final_value(m, token):
    if (
        not m.get("closed")
        or (m.get("resolutionStatus") or m.get("umaResolutionStatus")) != "resolved"
    ):
        return None
    values = dict(
        zip(
            json.loads(m["clobTokenIds"]),
            map(float, json.loads(m["outcomePrices"])),
            strict=True,
        )
    )
    if sorted(values.values()) in ([0, 1], [0.5, 0.5]):
        return values.get(token)


def settle(rows, now):
    open_rows = [r for r in rows if r["status"] == "open"]
    markets = metadata(open_rows, True)
    for r in open_rows:
        m = markets.get(r["condition"])
        if not m:
            continue
        v = final_value(m, r["token"])
        if v is not None:
            profit = (v - float(r["ask"])) * float(r["shares"]) - float(r["fee"])
            if r.get("later_status") == "filled":
                r["later_pnl"] = round(
                    (v - float(r["later_ask"])) * float(r["later_shares"])
                    - float(r["later_fee"]),
                    5,
                )
            r.update(
                status="settled",
                payout=v,
                pnl=round(profit, 5),
                settled_at=now.isoformat(),
            )


def evaluate(s, m, book, now, queued, max_age=MAX_AGE):
    r = dict.fromkeys(FIELDS, "")
    r.update(
        s,
        checked_at=now.isoformat(),
        lag_s=int(now.timestamp()) - s["source_time"],
        status="pass_unavailable",
    )
    if not m or not (
        m.get("active") and m.get("acceptingOrders") and m.get("closed") is False
    ):
        return r
    try:
        outcomes = dict(
            zip(json.loads(m["clobTokenIds"]), json.loads(m["outcomes"]), strict=True)
        )
        if (
            len(outcomes) != 2
            or s["token"] not in outcomes
            or s["condition"] != m["conditionId"]
        ):
            return r
        r.update(question=safe(m["question"]), outcome=safe(outcomes[s["token"]]))
        if r.get("category") not in categories.SPORTS:
            sport = categories.sport_kind(r["event"], r["question"])
            if sport or m.get("sportsMarketType") or m.get("gameId"):
                r["category"] = sport or "Sports"
        if not 0 <= r["lag_s"] <= max_age:
            r.update(status="pass_late")
            return r
        q = quote(book, s["condition"], now)
        if (
            not q
            or book["asset_id"] != s["token"]
            or float(book["timestamp"]) / 1000 < s["source_time"] + DELAY
            or now.timestamp() - float(book["timestamp"]) / 1000 > 60
        ):
            return r
        price, depth = q
        r.update(ask=price, depth=depth)
        shares = math.floor(STAKE / price * 100) / 100
        if (
            price >= 0.90
            or price - s["source_price"] > min(0.025, 0.15 * s["source_price"]) + 1e-9
        ):
            r.update(status="pass_price")
        elif shares > depth or shares < float(m["orderMinSize"]):
            r.update(status="pass_depth")
        else:
            r.update(
                status="open",
                shares=shares,
                fee=fee(m, price, shares),
                notice=("queued" if categories.notify(r) else "silent")
                if queued
                else "paper",
            )
    except ERRORS:
        r.update(status="pass_unavailable")
    return r


def enter(rows, ideas, queued, stop):
    seen = {r["event"] for r in rows}
    chosen = []
    for s in sorted(
        ideas,
        key=lambda x: (
            x.get("category") not in categories.FOCUS,
            not categories.notify(x),
            -x["wallets"],
            -x["source_usd"],
            x["token"],
        ),
    ):
        if s["event"] not in seen and re.fullmatch("[A-Za-z0-9_-]+", s["event"]):
            chosen.append(s)
            seen.add(s["event"])
    if not chosen:
        return
    time.sleep(DELAY)
    markets = metadata(chosen, False)
    orderbooks = books([r["token"] for r in chosen], print)
    now = datetime.now(UTC)
    if now >= stop:
        return
    for s in chosen:
        row = evaluate(s, markets.get(s["condition"]), orderbooks.get(s["token"]), now, queued)
        exposure.apply(row, rows)
        rows.append(row)


def follow_up(rows, now):
    """One extra quote after Telegram acceptance, isolated from the primary test."""
    pending = []
    for r in rows:
        if (
            r["status"] != "open"
            or r.get("later_status")
            or r["notice"] in ("queued", "expired", "paper", "silent", "")
        ):
            continue
        receipt = datetime.fromisoformat(r["notice"])
        seconds = (now - receipt).total_seconds()
        if seconds > 900:
            r.update(later_status="missed", later_seconds=int(seconds))
        elif seconds >= 60:
            pending.append(r)
    if not pending:
        return
    try:
        markets = metadata(pending, False)
        quotes = books([r["token"] for r in pending], print)
    except ERRORS:
        for r in pending:
            r.update(later_status="pass_unavailable")
        return
    checked = datetime.now(UTC)
    for r in pending:
        receipt = datetime.fromisoformat(r["notice"])
        r["later_seconds"] = int((checked - receipt).total_seconds())
        if r["later_seconds"] > 900:
            r.update(later_status="missed")
            continue
        # The later book must postdate receipt, even if the last trade was much earlier.
        candidate = dict(
            r,
            source_time=int(receipt.timestamp()),
            source_price=float(r["source_price"]),
        )
        quote_row = evaluate(
            candidate,
            markets.get(r["condition"]),
            quotes.get(r["token"]),
            checked,
            False,
            max_age=900,
        )
        r.update(
            later_status="filled"
            if quote_row["status"] == "open"
            else quote_row["status"],
            later_ask=quote_row["ask"],
            later_shares=quote_row["shares"],
            later_fee=quote_row["fee"],
        )


def card(r):
    topic = f"Topic · {r['topics']}\n" if r.get("topics") else ""
    return (
        f"{topic}"
        f"🔎 PAPER · {r['category']} · {r['signal']}\n{r['question']}\n"
        f"{r['outcome']} · {r['wallets']} account(s) · ${float(r['source_usd']):,.0f} observed\n"
        f"Source {100 * float(r['source_price']):.2f}¢ → ask {100 * float(r['ask']):.2f}¢ · {r['lag_s']}s lag\n"
        f"{r['shares']} paper shares · ${float(r['fee']):.3f} fee · hold to settlement\n"
        f"https://polymarket.com/event/{r['event']}"
    )
