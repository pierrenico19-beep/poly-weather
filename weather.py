"""Station-day extrema with an independent Open-Meteo envelope. All inputs in °C."""

import csv
import json
import math
import re
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from urllib.error import HTTPError
from urllib.request import urlopen

from public import get

AWC = "https://aviationweather.gov/api/data/metar"
HKO = "https://data.weather.gov.hk/weatherAPI/hko_data/regional-weather/latest_since_midnight_maxmin.csv"
OM = "https://api.open-meteo.com/v1/forecast"
MAX_CACHE_AGE = 20 * 60


MODELS = {
    "ECMWF": "ecmwf_ifs",
    "GFS": "gfs_seamless",
    "ICON": "icon_seamless",
    "MF": "meteofrance_seamless",
}


@dataclass(frozen=True)
class Projection:
    day: list
    remaining: list
    error: float  # Observed minus modeled at the most recent observation.


@dataclass(frozen=True)
class Weather:
    observed: list
    asof: datetime
    models: dict[str, Projection]
    cached_at: int | None = None


def batches(items, size):
    for i in range(0, len(items), size):
        yield items[i : i + size]


def routine_temp(row):
    raw = row["rawOb"].strip()
    if row.get("metarType") == "SPECI" or raw.startswith("SPECI"):
        return None
    remark = re.search(r"\bT([01])(\d{3})\d{4}\b", raw)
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


def combine(observation, hourly, now, *, station=True):
    obs, stamp, _, _ = observation
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    start = math.floor(midnight.timestamp() / 3600)
    end = math.ceil((midnight + timedelta(days=1)).timestamp() / 3600)
    current = math.floor(now.timestamp() / 3600)
    times = hourly["time"]
    if len(set(times)) != len(times) or not obs:
        raise ValueError("invalid time series")
    models = {}
    for name, slug in MODELS.items():
        series = dict(zip(times, hourly["temperature_2m_" + slug], strict=True))
        day = [series[h * 3600] for h in range(start, current + 1)]
        future = [series[h * 3600] for h in range(current, end + 1)]
        if not all(
            isinstance(t, (float, int)) and -90 < t < 65 for t in obs + day + future
        ):
            raise ValueError("incomplete model or station data")
        bias = 0.0
        if station:
            # Interpolate to the actual station report minute, including fractional-hour zones.
            hour, second = divmod(int(stamp.timestamp()), 3600)
            a, b = series[hour * 3600], series[(hour + 1) * 3600]
            bias = obs[-1] - (a + (b - a) * second / 3600)
        models[name] = Projection(day, future, bias)
    return Weather(obs, stamp, models)


def forecast_batches(codes, observations, log):
    """Retry one failed multi-station request in two independent groups."""
    pending = [(group, True) for group in batches(codes, 25)]
    while pending:
        group, may_split = pending.pop(0)
        try:
            models = get(
                OM,
                retry_rate_limit=False,
                latitude=",".join(str(observations[c][2]) for c in group),
                longitude=",".join(str(observations[c][3]) for c in group),
                past_days=1,
                forecast_days=2,
                hourly="temperature_2m",
                models=",".join(MODELS.values()),
                timeformat="unixtime",
                timezone="GMT",
            )
            if isinstance(models, dict):
                models = [models]
            if not isinstance(models, list) or len(models) != len(group):
                raise ValueError("location count")
        except (OSError, EOFError, ValueError) as exc:
            status = exc.code if isinstance(exc, HTTPError) else None
            reason = f"HTTP {status}" if status else type(exc).__name__
            log("Open-Meteo", reason, f"({','.join(group)})")
            # The HTTP client has already retried transient failures.
            # Never split to work around provider limits or access denials.
            if status in (401, 403, 429):
                return
            if may_split and len(group) > 1 and (
                status is None or status >= 500 or status in (400, 408, 413, 414, 422)
            ):
                mid = len(group) // 2
                pending.extend([(group[:mid], False), (group[mid:], False)])
                print("Retrying Open-Meteo in two smaller batches", flush=True)
            continue
        yield from zip(group, models, strict=True)


def read_cache(path):
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf8"))
        if isinstance(data, dict):
            return data
    except (OSError, ValueError):
        pass
    print("Ignoring unreadable forecast cache", flush=True)
    return {}


def write_cache(path, cache):
    path.parent.mkdir(exist_ok=True, parents=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(cache, sort_keys=True, separators=(",", ":")) + "\n",
                   encoding="utf8")
    tmp.replace(path)


def forecasts(stations, observations, cache, log):
    """Only cache model series. Always recompute with this scan's observations."""
    recent, result, refresh = {}, {}, []
    for code, obs in observations.items():
        local = stations[code]
        entry = cache.get(code)
        try:
            if entry is not None:
                age = local.timestamp() - entry["at"]
                if (type(entry["at"]) is int and 0 <= age <= MAX_CACHE_AGE
                        and entry["day"] == local.date().isoformat()
                        and entry["coords"] == list(obs[2:])):
                    w = combine(obs, entry["hourly"], local, station=code != "HKO")
                    recent[code] = replace(w, cached_at=entry["at"])
                    if age < 300:  # duplicate/backup trigger
                        continue
        except (ValueError, KeyError, TypeError, IndexError, OverflowError):
            log(code, "invalid forecast cache")
        refresh.append(code)

    for code, model in forecast_batches(refresh, observations, log):
        obs, local = observations[code], stations[code]
        # Never mask a grid mismatch or an incomplete new forecast.
        recent.pop(code, None)
        try:
            if not (abs(model["latitude"] - obs[2]) <= 0.25
                    and abs(model["longitude"] - obs[3]) <= 0.25):
                raise ValueError("grid mismatch")
            hourly = model["hourly"]
            result[code] = combine(obs, hourly, local, station=code != "HKO")
            cache[code] = dict(at=int(local.timestamp()), day=local.date().isoformat(),
                               coords=list(obs[2:]), hourly=hourly)
        except (ValueError, KeyError, TypeError) as e:
            log(code, str(e))
    if recent:
        print("Reused validated Open-Meteo forecasts (seconds old):",
              {c: int(stations[c].timestamp() - w.cached_at) for c, w in recent.items()},
              flush=True)
    result.update(recent)
    for code in list(cache):
        if code not in result:
            del cache[code]
    return result


def fetch(stations, log, cache=None):
    """stations maps official station codes to aware local datetimes."""
    observations = {}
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
    return forecasts(stations, observations, cache if cache is not None else {}, log)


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


def extremes(w, high):
    if set(w.models) != set(MODELS):
        raise ValueError("Four complete models required")
    extreme = max if high else min
    return {name: extreme(w.models[name].remaining) for name in MODELS}


def locked(label, high, w, buffer_c, max_spread=2.0, provisional=False, audit=None):
    lo, hi, u = bounds(label)
    scale = 1.8 if u == "F" else 1.0
    offset = 32 if u == "F" else 0.0
    extreme = max if high else min
    seen = extreme(w.observed)
    peaks = extremes(w, high)
    model = extreme(extreme(f.day) for f in w.models.values())
    left = extreme(peaks.values())
    spread = max(peaks.values()) - min(peaks.values())
    # Only shift predictions toward the dangerous side. Never relax the raw bound.
    guarded = extreme(
        peaks[name] + extreme(0.0, w.models[name].error) for name in MODELS
    )
    bound = extreme(seen, model, guarded)
    low_c, high_c = (lo - offset) / scale, (hi - offset) / scale
    crossed = seen >= high_c + buffer_c if high else seen <= low_c - buffer_c
    forecast = bound <= low_c - buffer_c if high else bound >= high_c + buffer_c
    # observed() has already merged corrections by observation timestamp.
    # Seeing one anomalous report in multiple scans is never confirmation.
    confirmations = sum(
        (t >= high_c + buffer_c if high else t <= low_c - buffer_c)
        for t in w.observed
    ) if not provisional else 0
    if audit is not None:
        audit.update(observed_c=seen, guarded_c=round(guarded, 3),
                     spread_c=round(spread, 3), confirmations=confirmations)
        audit["weather"] = (
            "crossed" if confirmations >= 2 else
            "needs_second_report" if confirmations else
            "forecast" if forecast and spread <= max_spread else
            "model_disagreement" if forecast else "reachable"
        )
    if crossed and confirmations >= 2:
        reason, edge = "crossed", hi if high else lo
    elif forecast and spread <= max_spread:
        reason, edge = "forecast", lo if high else hi
    else:
        return None

    def convert(x):
        return round(x * scale + offset, 3)

    return {
        "reason": reason,
        "edge": edge,
        "unit": u,
        "observed": convert(seen),
        "forecast": convert(left),
        "model": convert(model),
        "asof": w.asof.isoformat(),
        "guarded": convert(guarded),
        "spread_c": round(spread, 3),
        **{k.lower(): convert(v) for k, v in peaks.items()},
    }
