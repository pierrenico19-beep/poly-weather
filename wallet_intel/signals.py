"""Public data only. No user profiles or transaction IDs are written to disk."""

import re
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from math import isfinite
from time import time

from public import DATA
from wallet_intel.reads import get
from wallet_intel import categories, reads

WINDOW = 1800
MAX_AGE = 600
MAX_USERS = 200
PAGE_LIMIT = 12
DAY = 86400
ERRORS = (
    OSError,
    ValueError,
    TypeError,
    IndexError,
    KeyError,
    ArithmeticError,
    EOFError,
)


def recent(now):
    params = {
        "limit": 500,
        "taker_only": "true",
        "filter_type": "CASH",
        "filter_amount": 100,
        "start": now - WINDOW,
    }
    trades = {}
    for page in range(PAGE_LIMIT):
        reply = get(DATA + "/trades", **params)
        batch = reply["data"]
        for t in batch:
            if (
                0 <= now - t["timestamp"] <= WINDOW
                and float(t["price"]) * float(t["size"]) >= 99.99999
            ):
                # Identical fills within one transaction count once, conservatively.
                key = tuple(
                    t[k]
                    for k in (
                        "transaction_hash",
                        "proxy_wallet",
                        "token_id",
                        "side",
                        "price",
                        "size",
                    )
                )
                trades[key] = t
        if (
            not batch
            or min(t["timestamp"] for t in batch) <= now - WINDOW
            or not reply["pagination"]["has_more"]
        ):
            return list(trades.values()), False
        cursor = reply["pagination"]["next_cursor"]
        if not cursor or cursor == params.get("cursor"):
            break
        params["cursor"] = cursor
    return list(trades.values()), True


HISTORY_LIMIT = 500
MIN_CATEGORY_EVENTS = 10
MIN_ROI = 0.10


class IncompleteHistory(ValueError):
    """An ambiguous position must never inflate a trader's profitability."""


def history(user):
    """Fetch both sides of the lifecycle in the same order before taking a joint sample."""
    rows = {}
    for status in ("CLOSED", "REDEEMABLE"):
        response = get(
            DATA + "/positions",
            user=user,
            status=status,
            limit=HISTORY_LIMIT,
            sort_by="TIMESTAMP",
            sort_direction="DESC",
        )
        batch = response["data"]
        if response["pagination"]["has_more"] and len(batch) < HISTORY_LIMIT:
            raise IncompleteHistory("Truncated history")
        for p in batch:
            if (
                p["status"] != status
                or not p["token_id"]
                or not p["condition_id"]
                or not p["event_slug"]
            ):
                raise IncompleteHistory("Invalid history")
            if status == "REDEEMABLE" and (
                not p["redeemable"] or float(p["current_price"]) not in (0, 0.5, 1)
            ):
                raise IncompleteHistory("Inconsistent redeemable position")
            key = (p["condition_id"], p["token_id"])
            # A lifecycle change during these two reads must not count twice.
            if key in rows and rows[key] != p:
                raise IncompleteHistory("Conflicting position snapshots")
            rows[key] = p
    return sorted(rows.values(), key=lambda p: p["last_event_at"], reverse=True)[
        :HISTORY_LIMIT
    ]


def sample(positions, event, cutoff):
    return [
        p
        for p in positions
        if p["status"] in {"CLOSED", "REDEEMABLE"}
        and p["event_slug"]
        and p["event_slug"] != event
        and 0 < p["last_event_at"] < cutoff
    ]


def metrics(positions):
    events, months, markets = Counter(), Counter(), Counter()
    gross = 0.0
    for p in positions:
        value = float(p["total_pnl"])
        cost = float(p["avg_price"]) * float(p["total_size"])
        if not isfinite(value) or not isfinite(cost) or cost <= 0:
            raise IncompleteHistory("Invalid position economics")
        gross += cost
        events[p["event_slug"]] += value
        months[datetime.fromtimestamp(p["last_event_at"], UTC).strftime("%Y-%m")] += (
            value
        )
        markets[p["condition_id"]] += 1
    pnl = sum(events.values())
    return {
        "markets": len(markets),
        "events": len(events),
        "profitable_months": sum(v > 0 for v in months.values()),
        "multiple": sum(v > 1 for v in markets.values()),
        "roi": pnl / gross if gross else 0.0,
        "ex_best": pnl - max(events.values(), default=0.0),
    }


def consistent(positions, event, cutoff):
    m = metrics(sample(positions, event, cutoff))
    return (
        m["markets"] >= 100
        and m["multiple"] < 0.1 * m["markets"]
        and m["profitable_months"] >= 3
        and m["roi"] >= MIN_ROI
        and m["ex_best"] > 0
    )


def specialist(positions, trade, labels):
    category = trade["category"]
    if category in (categories.UNKNOWN, "Other"):
        return False
    rows = sample(positions, trade["event_slug"], trade["timestamp"])
    # Missing classifications must not remove just the losing part of a history.
    if any(
        labels.get(r["event_slug"], categories.UNKNOWN) == categories.UNKNOWN
        for r in rows
    ):
        return False
    relevant = [r for r in rows if labels[r["event_slug"]] == category]
    m = metrics(relevant)
    return (
        m["events"] >= MIN_CATEGORY_EVENTS and m["roi"] >= MIN_ROI and m["ex_best"] > 0
    )


def classify(user, buys, now):
    try:
        stats = get(DATA + "/user-stats", user=user)["data"]
        if not stats or not stats["join_date"]:
            return "unknown", []
        age = now - stats["join_date"]
        if 0 <= age < 3 * DAY and stats["trades"] <= 5:
            activity = get(DATA + "/activity", user=user, type="TRADE", limit=500)
            if activity["pagination"]["has_more"]:
                return "incomplete", []
            amounts = Counter()
            sold = set()
            tokens = defaultdict(set)
            for t in activity["data"]:
                if t["side"] == "BUY":
                    amounts[t["event_slug"]] += float(t["usdc_size"])
                    tokens[t["event_slug"]].add(t["token_id"])
                else:
                    sold.add(t["event_slug"])
            return "fresh", [
                t
                for t in buys
                if t["price"] < 0.30
                and t["event_slug"] not in sold
                and tokens[t["event_slug"]] == {t["token_id"]}
                and amounts[t["event_slug"]] > 0.80 * sum(amounts.values())
                and amounts[t["event_slug"]] + 0.01 >= t["cash"]
            ]
        pnl = stats.get("all_time_pnl") or {}
        if (
            age >= 90 * DAY
            and stats["trades"] >= 100
            and float(pnl.get("realized_market_pnl") or 0) >= 20000
            and float(pnl.get("position_pnl") or 0) >= 20000
        ):
            positions = history(user)
            short = [
                t
                for t in buys
                if t["cash"] >= 999.99999
                and consistent(positions, t["event_slug"], t["timestamp"])
            ]
            if not short:
                return "global_rejected", []
            labels = categories.lookup([p["event_slug"] for p in positions])
            if categories.UNKNOWN in labels.values():
                return "incomplete_categories", []
            qualified = [t for t in short if specialist(positions, t, labels)]
            return ("established" if qualified else "category_rejected"), qualified
        return "other", []
    except IncompleteHistory:
        return "incomplete_history", []
    except ERRORS:
        return "failed", []


def pool_buys(trades):
    groups = defaultdict(list)
    for t in trades:
        if t["event_slug"] and t["proxy_wallet"]:
            groups[t["proxy_wallet"], t["event_slug"]].append(t)
    for group in groups.values():
        if len({t["token_id"] for t in group}) > 1 or any(
            t["side"] != "BUY" for t in group
        ):
            continue
        size = sum(float(t["size"]) for t in group)
        cash = sum(float(t["price"]) * float(t["size"]) for t in group)
        if size > 0 and (cash >= 999.99999 or cash / size < 0.30):
            yield dict(
                max(group, key=lambda t: t["timestamp"]),
                price=cash / size,
                cash=cash,
                quantity=size,
            )


def build(groups, now):
    for (cohort, token), rows in groups.items():
        latest = max(rows, key=lambda t: t["timestamp"])
        if not 0 <= now - latest["timestamp"] <= MAX_AGE:
            continue
        if cohort == "fresh":
            if len(rows) >= 5 and sum(t["cash"] for t in rows) >= 999.99999:
                label = "Fresh cluster"
            elif any(
                t["cash"] >= 999.99999 and now - t["timestamp"] <= MAX_AGE for t in rows
            ):
                label = "Fresh concentration"
            else:
                continue
        else:
            label = "Established consensus" if len(rows) >= 3 else "Established"
        cash = sum(t["cash"] for t in rows)
        yield {
            "signal": label,
            "category": latest.get("category", categories.UNKNOWN),
            "rules": "v3",
            "token": token,
            "condition": latest["condition_id"],
            "event": latest["event_slug"],
            "wallets": len(rows),
            "source_usd": round(cash, 2),
            "source_price": round(cash / sum(t["quantity"] for t in rows), 6),
            "source_time": latest["timestamp"],
        }


def expired_round(slug, now):
    match = re.fullmatch(r"[a-z0-9]+-updown-(5|15)m-(\d{10})", slug)
    return bool(match and int(match[2]) + 60 * int(match[1]) <= now)


def discover(seen=frozenset()):
    with reads.budget(105):
        return _discover(seen)


def _discover(seen):
    now = int(time())
    trades, truncated = recent(now)
    # A truncated feed can hide an offsetting sale or the other side of a bet.
    if truncated:
        return [], dict(fills=len(trades), window_truncated=1, screened=0, signals=0)
    pooled = list(pool_buys(trades))
    live = [t for t in pooled if not expired_round(t["event_slug"], now)]
    # First decisions are frozen, even skips. Avoid replaying profiles for those events.
    buys = [t for t in live if t["event_slug"] not in seen]
    active = {t["token_id"] for t in buys if now - t["timestamp"] <= MAX_AGE}
    counts = Counter(t["token_id"] for t in buys if t["price"] < 0.30)
    by_user = defaultdict(list)
    for t in buys:
        if t["token_id"] in active and (
            t["cash"] >= 999.99999 or counts[t["token_id"]] >= 5
        ):
            by_user[t["proxy_wallet"]].append(t)
    labels = categories.lookup(
        [t["event_slug"] for group in by_user.values() for t in group]
    )
    for group in by_user.values():
        for t in group:
            t["category"] = labels[t["event_slug"]]

    def rank(u):
        return (
            any(t["category"] in categories.FOCUS for t in by_user[u]),
            any(t["category"] in categories.ALERTABLE for t in by_user[u]),
            max(t["timestamp"] for t in by_user[u]),
        )

    users = sorted(by_user, key=rank, reverse=True)[:MAX_USERS]
    out = Counter(
        fills=len(trades),
        window_truncated=int(truncated),
        eligible_wallets=len(by_user),
        expired_groups=len(pooled) - len(live),
        recorded_groups=len(live) - len(buys),
        over_cap=len(by_user) - len(users),
        screened=0,
        priority_wallets=sum(rank(u)[0] for u in users),
        unknown_events=sum(c == categories.UNKNOWN for c in labels.values()),
        feed_lag=now - max((t["timestamp"] for t in trades), default=0)
        if trades
        else -1,
    )
    groups = defaultdict(list)

    def screen(u):
        if reads.exhausted():
            return "deferred", []
        return classify(u, by_user[u], now)

    with ThreadPoolExecutor(16) as pool:
        for label, rows in pool.map(screen, users):
            if label != "deferred":
                out["screened"] += 1
            out[label] += 1
            for t in rows:
                groups[label, t["token_id"]].append(t)
    out["budget_exhausted"] = int(reads.exhausted())
    ideas = list(build(groups, int(time())))
    out["signals"] = len(ideas)
    return ideas, dict(out)
