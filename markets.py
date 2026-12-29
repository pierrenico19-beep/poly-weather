"""Public discovery, read-only NO depth and final settlement."""

import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

from public import CLOB, GAMMA, get
from weather import AWC, batches
from zones import DAILY, ZONES


def discover():
    params = {
        "tag_slug": "daily-temperature",
        "closed": "false",
        "active": "true",
        "limit": 100,
    }
    seen = set()
    events = {}
    while True:
        page = get(GAMMA + "/events/keyset", **params)
        for event in page["events"]:
            if DAILY.fullmatch(event["slug"]):
                events[event["id"]] = event
        cursor = page.get("next_cursor")
        if not cursor:
            return list(events.values())
        if cursor in seen:
            raise RuntimeError("Repeated discovery cursor")
        seen.add(cursor)
        params["after_cursor"] = cursor


def location(event, now, start):
    match = DAILY.fullmatch(event["slug"])
    local = now.astimezone(ZoneInfo(ZONES[match[2]]))
    day = datetime.strptime(match[3], "%B-%d-%Y").date()
    if day != local.date() or local.hour < start:
        return None
    if event.get("eventDate", day.isoformat()) != day.isoformat():
        raise ValueError("date mismatch")
    source = event.get("resolutionSource") or ""
    if source.startswith(AWC + "?") and "routine" in event["description"]:
        (code,) = parse_qs(urlsplit(source).query)["ids"]
        rules = event["description"]
        if not all(
            x in rules
            for x in (
                f"({code})",
                "SPECI",
                "nearest whole degree",
                match[1] + " temperature",
            )
        ):
            raise ValueError("unsupported station rules")
        if not re.fullmatch("[A-Z]{4}", code):
            raise ValueError("unknown ICAO")
    elif match[2] == "hong-kong" and "Hong Kong Observatory" in event["description"]:
        code = "HKO"
    else:
        raise ValueError("unknown resolution source")
    midnight = local.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(
        days=1
    )
    return code, local, midnight, match[1] == "highest"


def tokens(events):
    for event in events:
        for m in event["markets"]:
            if (
                m.get("closed")
                or m.get("resolutionStatus", "active") != "active"
                or not m.get("active")
                or not m.get("acceptingOrders")
                or not m.get("enableOrderBook")
            ):
                continue
            outcomes = json.loads(m["outcomes"])
            if sorted(outcomes) == ["No", "Yes"]:
                yield json.loads(m["clobTokenIds"])[outcomes.index("No")], event, m


def books(ids, log):
    def read(chunk):
        try:
            return get(CLOB + "/books", body=[{"token_id": i} for i in chunk])
        except (OSError, ValueError) as e:
            log("books", type(e).__name__)
            return []

    with ThreadPoolExecutor(4) as pool:
        return {
            b["asset_id"]: b
            for page in pool.map(read, batches(ids, 250))
            for b in page
            if b and b.get("asset_id")
        }


def quote(book, cid, now):
    if (
        book["market"] != cid
        or not -30 <= now.timestamp() - float(book["timestamp"]) / 1000 <= 180
    ):
        raise ValueError("wrong or stale book")
    asks = [
        (float(x["price"]), float(x["size"]))
        for x in book["asks"]
        if float(x["size"]) > 0
    ]
    if not asks:
        return None
    price = min(p for p, _ in asks)
    if not 0 < price < 1:
        return None
    if any(
        float(b["size"]) > 0 and float(b["price"]) >= price
        for b in book.get("bids", [])
    ):
        raise ValueError("crossed order book")
    return price, sum(q for p, q in asks if p == price)


def fee(m, price, shares):
    if m.get("feesEnabled") is False:
        return 0.0
    schedule = m["feeSchedule"]
    rate = float(schedule["rate"])
    if schedule["exponent"] != 1 or not 0 <= rate <= 1:
        raise ValueError("unknown fee schedule")
    return round(shares * rate * price * (1 - price), 5)


def payout(m):
    status = m.get("resolutionStatus") or m.get("umaResolutionStatus")
    if not m.get("closed") or status != "resolved":
        return None
    values = dict(
        zip(
            json.loads(m["outcomes"]),
            map(float, json.loads(m["outcomePrices"])),
            strict=True,
        )
    )
    if set(values) == {"Yes", "No"} and sorted(values.values()) in ([0, 1], [0.5, 0.5]):
        return values["No"]
    return None


def settle(rows, now, log):
    pending = {r["condition_id"]: r for r in rows if not r["pnl"]}
    for chunk in batches(list(pending), 40):
        try:
            markets = get(
                GAMMA + "/markets/keyset",
                closed="true",
                condition_ids=chunk,
                limit=len(chunk),
            )["markets"]
            for m in markets:
                if m["conditionId"] not in chunk:
                    continue
                value = payout(m)
                if value is None:
                    continue
                row = pending[m["conditionId"]]
                net = (value - float(row["price"])) * float(row["shares"]) - float(
                    row["fee"]
                )
                row.update(payout=str(value), pnl=f"{net:.6f}", settled=now.isoformat())
        except (OSError, ValueError, KeyError, TypeError) as e:
            log("settlement", type(e).__name__)
