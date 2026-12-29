"""Public discovery, read-only NO depth and final settlement."""

import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from public import CLOB, GAMMA, get
from weather import AWC, OM, batches
from zones import DAILY, ZONES

TAGS = ("daily-temperature", "highest-temperature", "lowest-temperature", "weather")


def events_for(tag):
    params = {
        "tag_slug": tag,
        "closed": "false",
        "active": "true",
        "limit": 100,
    }
    seen = set()
    events = {}
    while True:
        page = get(GAMMA + "/events/keyset", **params)
        for event in page["events"]:
            if (
                DAILY.fullmatch(event["slug"])
                or tag != "weather"
                or re.search(
                    r"\b(highest|lowest|maximum|minimum) temperature in .+ on ",
                    event.get("title", ""),
                    re.IGNORECASE,
                )
            ):
                events[event["id"]] = event
        cursor = page.get("next_cursor")
        if not cursor:
            return list(events.values())
        if cursor in seen:
            raise RuntimeError("Repeated discovery cursor")
        seen.add(cursor)
        params["after_cursor"] = cursor


def discover(sources=None):
    """Use overlapping catalogues, keeping the most recently updated copy of each event."""

    def read(tag):
        try:
            return tag, events_for(tag)
        except (KeyError, ValueError, TypeError, OSError, RuntimeError) as exc:
            print("Discovery failed", tag, type(exc).__name__)
            return tag, None

    events = {}
    with ThreadPoolExecutor(4) as pool:
        for tag, page in pool.map(read, TAGS):
            if sources is not None:
                sources[tag] = len(page) if page is not None else None
            for event in page or []:
                old = events.get(event["id"])
                if not old or (event.get("updatedAt") or "") > (
                    old.get("updatedAt") or ""
                ):
                    events[event["id"]] = event
    return list(events.values())


def station(event):
    source = event.get("resolutionSource") or ""
    if source.startswith(AWC + "?"):
        (code,) = parse_qs(urlsplit(source).query)["ids"]
        if re.fullmatch("[A-Z]{4}", code):
            return code
    if "Hong Kong Observatory" in event.get("description", ""):
        return "HKO"
    raise ValueError("unsupported source")


def timezones(events, log):
    """The known city names accelerate lookup. Newly listed airports work without editing code."""
    zones = dict(ZONES)
    unknown = {}
    for event in events:
        match = DAILY.fullmatch(event["slug"])
        if not match or match[2] in zones:
            continue
        try:
            code = station(event)
            if code != "HKO":
                unknown.setdefault(code, set()).add(match[2])
        except (ValueError, KeyError, TypeError):
            continue
    for codes in batches(sorted(unknown), 20):
        try:
            stations = get(
                "https://aviationweather.gov/api/data/stationinfo",
                ids=",".join(codes),
                format="json",
            )
            sites = {r["icaoId"]: r for r in stations if r["icaoId"] in codes}
            if not sites:
                continue
            data = get(
                OM,
                latitude=",".join(str(r["lat"]) for r in sites.values()),
                longitude=",".join(str(r["lon"]) for r in sites.values()),
                timezone="auto",
                forecast_days=1,
            )
            if isinstance(data, dict):
                data = [data]
            if len(data) != len(sites):
                raise ValueError("missing time zones")
            for (code, r), result in zip(sites.items(), data, strict=True):
                if (
                    abs(result["latitude"] - r["lat"]) > 0.25
                    or abs(result["longitude"] - r["lon"]) > 0.25
                ):
                    continue
                zone = ZoneInfo(result["timezone"])
                for city in unknown[code]:
                    zones[city] = zone.key
        except (OSError, KeyError, ValueError, TypeError) as exc:
            log("station time zones", type(exc).__name__)
    return zones


def location(event, now, start, zones=None):
    match = DAILY.fullmatch(event["slug"])
    if not match:
        raise ValueError("unrecognized daily event format")
    try:
        local = now.astimezone(ZoneInfo((zones or ZONES)[match[2]]))
    except (KeyError, ZoneInfoNotFoundError) as e:
        raise ValueError("unverified time zone") from e
    day = datetime.strptime(match[3], "%B-%d-%Y").date()
    if day != local.date() or local.hour < start:
        return None
    if event.get("eventDate", day.isoformat()) != day.isoformat():
        raise ValueError("date mismatch")
    starts = {
        m.get("eventStartTime") for m in event["markets"] if m.get("eventStartTime")
    }
    if any(
        datetime.fromisoformat(t).astimezone(local.tzinfo)
        != local.replace(hour=0, minute=0, second=0, microsecond=0)
        for t in starts
    ):
        raise ValueError("station midnight mismatch")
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


def tokens(events, log=print):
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
            try:
                outcomes = json.loads(m["outcomes"])
                ids = json.loads(m["clobTokenIds"])
                if (
                    sorted(outcomes) != ["No", "Yes"]
                    or len(ids) != 2
                    or not m.get("conditionId")
                ):
                    raise ValueError("unsupported market")
                yield ids[outcomes.index("No")], event, m
            except (KeyError, ValueError, TypeError, IndexError) as e:
                log(event["slug"], type(e).__name__)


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


def fresh(book, cid, now):
    try:
        return (
            book["market"] == cid
            and -30 <= now.timestamp() - float(book["timestamp"]) / 1000 <= 180
        )
    except (KeyError, TypeError, ValueError):
        return False


def quote(book, cid, now):
    if not fresh(book, cid, now):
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
