"""Station-day extrema with an independent Open-Meteo envelope. All inputs in °C."""

import csv
import math
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from urllib.request import urlopen

from public import get

AWC = "https://aviationweather.gov/api/data/metar"
HKO = "https://data.weather.gov.hk/weatherAPI/hko_data/regional-weather/latest_since_midnight_maxmin.csv"
OM = "https://api.open-meteo.com/v1/forecast"


@dataclass(frozen=True)
class Weather:
    observed: list
    model_day: list
    remaining: list
    asof: datetime


def batches(items, size):
    for i in range(0, len(items), size):
        yield items[i : i + size]


def routine_temp(row):
    raw = row["rawOb"].strip()
    if row.get("metarType") == "SPECI" or raw.startswith("SPECI"):
        return None
    remark = re.search(r"\bT([01])(\d{3})(?:\d{4})?\b", raw)
    if remark:
        return int(remark[2]) / 10 * (-1 if remark[1] == "1" else 1)
    body = re.search(
        r"(?:^|\s)(M?)(\d{2})/(?:M?\d\d|//)?(?=\s|$)", raw.split(" RMK")[0]
    )
    if body:
        return int(body[2]) * (-1 if body[1] else 1)
    return None


def observed(rows, now):
    start = now.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    by_time = {}
    for row in sorted(rows, key=lambda r: r["receiptTime"]):
        ts = row["obsTime"]
        if (
            start <= ts <= now.timestamp()
            and row.get("metarType") != "SPECI"
            and not row["rawOb"].startswith("SPECI")
        ):
            by_time[ts] = routine_temp(row)
    times = sorted(t for t, x in by_time.items() if x is not None)
    if not times or now.timestamp() - times[-1] > 90 * 60:
        raise ValueError("stale station")
    if max(b - a for a, b in zip([start] + times, times)) > 120 * 60:
        raise ValueError("incomplete station day")
    latest = max(rows, key=lambda x: x["obsTime"])
    return (
        [by_time[t] for t in times],
        datetime.fromtimestamp(times[-1], UTC),
        latest["lat"],
        latest["lon"],
    )


def hk(now):
    with urlopen(HKO, timeout=12) as resp:
        data = csv.reader(resp.read().decode("utf-8-sig").splitlines())
        ts, _, high, low = next(row for row in data if row[1] == "HK Observatory")
    stamp = datetime.strptime(ts, "%Y%m%d%H%M").replace(tzinfo=now.tzinfo)
    if stamp.date() != now.date() or not 0 <= (now - stamp).total_seconds() <= 5400:
        raise ValueError("stale HKO")
    return [float(low), float(high)], stamp, 22.302, 114.174


def combine(observation, hourly, now):
    obs, stamp, _, _ = observation
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    start = math.floor(midnight.timestamp() / 3600)
    end = math.ceil((midnight + timedelta(days=1)).timestamp() / 3600)
    current = math.floor(now.timestamp() / 3600)
    series = dict(zip(hourly["time"], hourly["temperature_2m"], strict=True))
    # Bracket partial hours, including half-hour zones and the last hour before midnight.
    day = [series[h * 3600] for h in range(start, current + 1)]
    future = [series[h * 3600] for h in range(current, end + 1)]
    if not all(
        isinstance(t, (float, int)) and -90 < t < 65 for t in obs + day + future
    ):
        raise ValueError("invalid weather")
    return Weather(obs, day, future, stamp)


def fetch(stations, log):
    """stations maps official station codes to aware local datetimes."""
    observations, result = {}, {}
    for codes in batches([s for s in stations if s != "HKO"], 6):
        try:
            rows = get(AWC, ids=",".join(codes), format="json", hours=26)
        except (OSError, ValueError) as e:
            log("METAR request", type(e).__name__)
            continue
        for code in codes:
            try:
                observations[code] = observed(
                    [r for r in rows if r["icaoId"] == code], stations[code]
                )
            except (ValueError, KeyError, TypeError) as e:
                log(code, str(e))
    if "HKO" in stations:
        try:
            observations["HKO"] = hk(stations["HKO"])
        except (StopIteration, OSError, ValueError, IndexError) as e:
            log("HKO", type(e).__name__)
    for codes in batches(list(observations), 25):

        def coords(i, codes=codes):
            return ",".join(str(observations[s][i]) for s in codes)

        try:
            models = get(
                OM,
                latitude=coords(2),
                longitude=coords(3),
                past_days=1,
                forecast_days=2,
                hourly="temperature_2m",
                timeformat="unixtime",
                timezone="GMT",
            )
            if isinstance(models, dict):
                models = [models]
            if len(models) != len(codes):
                raise ValueError("location count")
        except (OSError, ValueError) as e:
            log("Open-Meteo", type(e).__name__)
            continue
        for code, model in zip(codes, models):
            try:
                obs = observations[code]
                if (
                    abs(model["latitude"] - obs[2]) > 0.25
                    or abs(model["longitude"] - obs[3]) > 0.25
                ):
                    raise ValueError("grid mismatch")
                result[code] = combine(obs, model["hourly"], stations[code])
            except (ValueError, KeyError, TypeError) as e:
                log(code, str(e))
    return result


def bounds(label):
    """Edges before rounding to whole market units."""
    label = label.replace("−", "-")
    single = re.fullmatch(r"(-?\d+)°([FC])( or below| or higher)?", label)
    pair = re.fullmatch(r"(-?\d+)°([FC]) to (-?\d+)°\2", label)
    if single:
        n, unit, tail = single.groups()
        return (
            -math.inf if tail == " or below" else int(n) - 0.5,
            math.inf if tail == " or higher" else int(n) + 0.5,
            unit,
        )
    if pair and int(pair[3]) >= int(pair[1]):
        return int(pair[1]) - 0.5, int(pair[3]) + 0.5, pair[2]
    raise ValueError("unknown temperature bucket")


def locked(label, high, w, buffer_c):
    lo, hi, u = bounds(label)
    scale = 1.8 if u == "F" else 1
    offset = 32 if u == "F" else 0
    extreme = max if high else min
    seen, model, left = [
        extreme(xs) * scale + offset for xs in (w.observed, w.model_day, w.remaining)
    ]
    margin = buffer_c * scale
    # A recorded high cannot fall. A recorded low cannot rise.
    if (high and seen >= hi + margin) or (not high and seen <= lo - margin):
        reason, edge = "crossed", hi if high else lo
    elif (high and max(seen, model, left) <= lo - margin) or (
        not high and min(seen, model, left) >= hi + margin
    ):
        reason, edge = "forecast", lo if high else hi
    else:
        return None
    return {
        "reason": reason,
        "edge": edge,
        "unit": u,
        "observed": round(seen, 3),
        "forecast": round(left, 3),
        "model": round(model, 3),
        "asof": w.asof.isoformat(),
    }
