"""Public data only. No user profiles or transaction IDs are written to disk."""

from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from time import time

from public import DATA, get

WINDOW = 1800
MAX_AGE = 600
MAX_USERS = 100
PAGE_LIMIT = 6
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


def consistent(positions, event, cutoff):
    # Exclude this event and any outcomes updated after the source fill.
    events, months, markets = Counter(), Counter(), Counter()
    gross = 0.0
    for p in positions:
        if (
            p["status"] != "CLOSED"
            or not p["event_slug"]
            or p["event_slug"] == event
            or not 0 < p["last_event_at"] < cutoff
        ):
            continue
        value = float(p["total_pnl"])
        cost = float(p["avg_price"]) * float(p["total_size"])
        if cost <= 0:
            continue
        gross += cost
        events[p["event_slug"]] += value
        months[datetime.fromtimestamp(p["last_event_at"], UTC).strftime("%Y-%m")] += (
            value
        )
        markets[p["condition_id"]] += 1
    return (
        len(markets) >= 100
        and sum(v > 1 for v in markets.values()) / len(markets) < 0.1
        and sum(v > 0 for v in months.values()) >= 3
        and sum(events.values()) >= 0.10 * gross
        and sum(events.values()) > max(events.values())
    )


def classify(user, buys, now):
    try:
        stats = get(DATA + "/user-stats", user=user)["data"]
        if not stats or not stats["join_date"]:
            return "unknown", []
        age = now - stats["join_date"]
        if 0 <= age < 3 * DAY and stats["trades"] <= 5:
            history = get(DATA + "/activity", user=user, type="TRADE", limit=500)
            if history["pagination"]["has_more"]:
                return "incomplete", []
            amounts = Counter()
            sold = set()
            tokens = defaultdict(set)
            for t in history["data"]:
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
            positions = get(
                DATA + "/positions",
                user=user,
                status="CLOSED",
                limit=500,
                sort_by="TIMESTAMP",
                sort_direction="DESC",
            )["data"]
            return "established", [
                t
                for t in buys
                if t["cash"] >= 999.99999
                and consistent(positions, t["event_slug"], t["timestamp"])
            ]
        return "other", []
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
            "token": token,
            "condition": latest["condition_id"],
            "event": latest["event_slug"],
            "wallets": len(rows),
            "source_usd": round(cash, 2),
            "source_price": round(cash / sum(t["quantity"] for t in rows), 6),
            "source_time": latest["timestamp"],
        }


def discover():
    now = int(time())
    trades, truncated = recent(now)
    buys = list(pool_buys(trades))
    active = {t["token_id"] for t in buys if now - t["timestamp"] <= MAX_AGE}
    counts = Counter(t["token_id"] for t in buys if t["price"] < 0.30)
    by_user = defaultdict(list)
    for t in buys:
        if t["token_id"] in active and (
            t["cash"] >= 999.99999 or counts[t["token_id"]] >= 5
        ):
            by_user[t["proxy_wallet"]].append(t)
    users = sorted(
        by_user, key=lambda u: max(t["timestamp"] for t in by_user[u]), reverse=True
    )[:MAX_USERS]
    out = Counter(
        fills=len(trades),
        window_truncated=int(truncated),
        eligible_wallets=len(by_user),
        screened=len(users),
        feed_lag=now - max((t["timestamp"] for t in trades), default=0)
        if trades
        else -1,
    )
    groups = defaultdict(list)
    with ThreadPoolExecutor(5) as pool:
        for label, rows in pool.map(lambda u: classify(u, by_user[u], now), users):
            out[label] += 1
            for t in rows:
                groups[label, t["token_id"]].append(t)
    ideas = list(build(groups, int(time())))
    out["signals"] = len(ideas)
    return ideas, dict(out)
