"""Single-pass weather screener. Only Telegram delivery has an external side effect."""

import argparse
from collections import Counter
import csv
import io
import json
import os
import secrets
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import markets
import performance
import reporting
import weather

OLD_FIELDS = [
    "condition_id",
    "entered",
    "city",
    "kind",
    "bucket",
    "station",
    "local_time",
    "cutoff",
    "price",
    "depth",
    "shares",
    "fee",
    "reason",
    "observed",
    "model",
    "forecast",
    "edge",
    "unit",
    "asof",
    "buffer_c",
    "event",
    "payout",
    "pnl",
    "settled",
    "sent",
]


V2_FIELDS = OLD_FIELDS + ["ecmwf", "gfs", "icon", "mf", "spread_c", "guarded", "version"]
FIELDS = V2_FIELDS + ["cached_forecast_at"]


@dataclass(frozen=True)
class Config:
    start: int = 16
    buffer: float = 2.0
    floor: float = 0.0
    ceiling: float = 0.90
    shares: int = 10
    spread: float = 2.0

    def __post_init__(self):
        if not (
            0 <= self.start <= 23
            and 0 < self.buffer <= 15
            and 0 <= self.floor < self.ceiling <= 1
            and 0 <= self.spread <= 10
            and self.shares >= 1
        ):
            raise ValueError("Invalid scan parameters")

    @classmethod
    def env(cls):
        val = os.environ.get
        return cls(
            int(val("START_HOUR", "16")),
            float(val("BUFFER_C", "2")),
            float(val("MIN_NO", "0")),
            float(val("MAX_NO", ".90")),
            int(val("PAPER_SHARES", "10")),
            float(val("MAX_SPREAD_C", "2")),
        )


def candidate(event, m, book, loc, obs, cfg, now, audit=None):
    code, local, midnight, high = loc
    detail = audit if audit is not None else {}

    def reject(reason):
        detail["decision"] = reason
        return None

    if now >= midnight or not 0 <= (now - obs.asof).total_seconds() <= 5400:
        return reject("expired_day_or_observation")
    if obs.cached_at is not None and not 0 <= now.timestamp() - obs.cached_at <= weather.MAX_CACHE_AGE:
        return reject("expired_forecast")
    if m.get("resolutionSource") and m["resolutionSource"] != event.get("resolutionSource"):
        raise ValueError("different source")
    if m.get("description") != event["description"]:
        raise ValueError("different rules")
    margin = cfg.buffer + (0.5 if code == "HKO" else 0)
    lock = weather.locked(
        m["groupItemTitle"], high, obs, margin, cfg.spread,
        provisional=code == "HKO", audit=detail,
    )
    if book is None:
        return reject("missing_book")
    quote = markets.quote(book, m["conditionId"], now)
    if quote is None:
        return reject("no_valid_ask")
    price, depth = quote
    detail.update(ask=price, depth=round(depth, 6))
    if lock is None:
        return reject(detail["weather"])
    if not cfg.floor <= price < cfg.ceiling:
        return reject("price")
    if depth < cfg.shares or cfg.shares < float(book["min_order_size"]):
        return reject("depth_or_minimum")
    city = event["title"].split(" in ", 1)[1].rsplit(" on ", 1)[0]
    info = dict(
        condition_id=m["conditionId"],
        entered=now.isoformat(),
        city=city,
        kind="HIGH" if high else "LOW",
        bucket=m["groupItemTitle"],
        station=code,
        local_time=now.astimezone(local.tzinfo).isoformat(),
        cutoff=midnight.isoformat(),
        price=price,
        depth=round(depth, 6),
        shares=cfg.shares,
        fee=markets.fee(m, price, cfg.shares),
        buffer_c=margin,
        event=event["slug"],
        payout="",
        pnl="",
        settled="",
        sent="",
        version="3",
        cached_forecast_at=datetime.fromtimestamp(obs.cached_at, UTC).isoformat()
        if obs.cached_at is not None else "",
        **lock,
    )
    return {k: str(v) for k, v in info.items()}


def scan(rows, cfg, samples=None, report=None, cache=None):
    now = datetime.now(UTC)
    errors = []

    def log(*args):
        errors.append(" ".join(args))
        print("Skip:", *args, flush=True)

    markets.settle(rows, now, log)
    if samples is not None:
        performance.resolve(samples, now)
    sources = {}
    events = markets.discover(sources)
    for tag, n in sources.items():
        if n is None:
            log(tag, "catalogue unavailable")
    listings = list(markets.tokens(events, log))
    zones = markets.timezones(events, log)
    skips = {}
    if not listings:
        raise RuntimeError("No active markets returned. Check Gamma schema.")
    locations = {}
    for event in events:
        try:
            loc = markets.location(event, now, cfg.start, zones)
            if loc:
                locations[event["id"]] = loc
        except (ValueError, KeyError, TypeError) as e:
            skips[event["id"]] = str(e)
            log(event["slug"], str(e))
    stations = {loc[0]: loc[1] for loc in locations.values()}
    with ThreadPoolExecutor(2) as pool:
        feed = pool.submit(weather.fetch, stations, log, cache)
        books = markets.books([t for t, _, _ in listings], log)
        observations = feed.result()
    seen = {r["condition_id"] for r in rows}
    before = len(rows)
    now = datetime.now(UTC)
    retry = {
        token: m["conditionId"]
        for token, event, m in listings
        if event["id"] in locations
        and not markets.fresh(books.get(token), m["conditionId"], now)
    }
    if retry:
        second = markets.books(list(retry), log)
        now = datetime.now(UTC)
        recovered = {
            token: b
            for token, b in second.items()
            if token in retry and markets.fresh(b, retry[token], now)
        }
        books.update(recovered)
        print(
            f"Rechecked {len(retry)} missing or stale books, recovered {len(recovered)}"
        )
    if samples is not None:
        for event in events:
            loc = locations.get(event["id"])
            if loc and loc[0] in observations:
                performance.record(samples, event, loc, observations[loc[0]], now)
    pending = {}
    decisions = []
    invalid = (ValueError, KeyError, TypeError, IndexError, OverflowError)

    def inspect(event, m, loc, book, stamp, detail):
        try:
            return candidate(event, m, book, loc, observations[loc[0]], cfg, stamp, detail)
        except invalid as e:
            detail["decision"] = str(e) if isinstance(e, ValueError) else "invalid_metadata"
            log(m["slug"], detail["decision"])
            return None

    for token, event, m in listings:
        loc = locations.get(event["id"])
        if not loc and event["id"] not in skips:
            continue  # Not yet in the local trading window.
        detail = dict(at=now.isoformat(timespec="seconds"), market=m["slug"])
        decisions.append(detail)
        if not loc:
            detail["decision"] = skips[event["id"]]
        elif m["conditionId"] in seen:
            detail["decision"] = "already_recorded"
        elif loc[0] not in observations:
            detail["decision"] = "weather_unavailable"
        else:
            row = inspect(event, m, loc, books.get(token), now, detail)
            if row:
                pending[token] = (row, event, m, loc, detail)

    if pending:
        time.sleep(1)
        refreshed = markets.books(list(pending), log)
        confirmed = datetime.now(UTC)
        for token, (initial, event, m, loc, detail) in pending.items():
            if m["conditionId"] in seen:
                detail["decision"] = "already_recorded"
                continue
            second = {}
            book = refreshed.get(token)
            row = inspect(event, m, loc, book, confirmed, second)
            detail.update(second_ask=second.get("ask", ""), second_depth=second.get("depth", ""))
            if not row:
                detail["decision"] = "recheck_" + second["decision"]
            elif float(book["timestamp"]) < float(books[token]["timestamp"]):
                detail["decision"] = "older_recheck"
            elif float(row["price"]) > float(initial["price"]):
                detail["decision"] = "price_worsened"
            else:
                detail["decision"] = "entered"
                seen.add(row["condition_id"])
                rows.append(row)
    reasons = Counter(d["decision"] for d in decisions)
    print("In-window decisions", dict(reasons))
    totals, details = performance.coverage(
        events,
        listings,
        books,
        zones,
        locations,
        observations,
        sources,
        skips,
        cfg.start,
        now,
    )
    if report is not None:
        report["decisions"] = decisions
        report["coverage"] = details + "\n## Latest scan decisions\n\n" + "\n".join(
            f"- {reason} · {n}" for reason, n in reasons.most_common()
        ) + "\n\n[Decision history by UTC day](weather-decisions/)\n"
    print(totals)
    health = (
        f"{len(events)} events · {len(books)}/{len(listings)} books · "
        f"{len(observations)}/{len(stations)} stations × 4 models · {len(errors)} warnings"
    )
    cached = sum(w.cached_at is not None for w in observations.values())
    if cached:
        health += f" · {cached} cached forecasts"
    print(health, "·", len(rows) - before, "new setups")
    if not books or (stations and not observations):
        raise RuntimeError("Missing entire feed. Check run logs.")
    return health


def card(r):
    price, shares, fee = map(float, (r["price"], r["shares"], r["fee"]))
    hours = (
        datetime.fromisoformat(r["cutoff"]) - datetime.fromisoformat(r["entered"])
    ).total_seconds() / 3600
    timing = (
        f"Resolution ≥{hours:.1f}h · HKO publication"
        if r["station"] == "HKO"
        else f"Est. resolution {hours:.1f}–{hours + 1:.1f}h"
    )
    u = "°" + r["unit"]
    models = ""
    label = "A · OBSERVED CROSSING" if r["reason"] == "crossed" else "B · FORECAST ONLY"
    if r.get("version") == "3" and r["reason"] == "crossed":
        label = "A · CROSSING CONFIRMED BY 2+ REPORTS"
    if r.get("version") in ("2", "3"):
        values = " · ".join(f"{k} {float(r[k.lower()]):.1f}" for k in weather.MODELS)
        models = f"{values}{u}\n"
        if r.get("cached_forecast_at"):
            models += f"Cached forecast from {r['cached_forecast_at'][11:16]} UTC\n"
        if r["reason"] == "forecast":
            models += f"Adjusted {float(r['guarded']):.1f}{u} · spread {float(r['spread_c']):.1f}°C\n"
    netwin = shares * (1 - price) - fee
    risk = price * shares + fee
    return (
        f"🌡 {r['city']} · {r['kind']} {r['bucket']} · NO {100 * price:.1f}¢\n"
        f"{label} · {r['station']} {r['local_time'][5:16].replace('T', ' ')} local\n"
        f"Observed {float(r['observed']):.2f}{u} · edge {r['edge']}{u} · forecast {float(r['forecast']):.1f}{u}\n"
        f"{models}"
        f"{timing} · {float(r['depth']):,.2f} shares at ask\n"
        f"Paper {shares:g} shares · fee ${fee:.4f} · break-even {price + fee / shares:.2%}\n"
        f"Win +${netwin:.2f} · loss −${risk:.2f}\n"
        f"https://polymarket.com/event/{r['event']}"
    )


def summary(rows, date, health):
    final = [r for r in rows if r["pnl"]]
    binary = [r for r in final if float(r["payout"]) in (0, 1)]
    wins = sum(float(r["payout"]) == 1 for r in binary)
    rate = f"{wins}/{len(binary)} ({wins / len(binary):.1%})" if binary else "—"
    avg = (
        f"{100 * sum(float(r['price']) for r in final) / len(final):.2f}¢"
        if final
        else "—"
    )
    profits = [float(r["pnl"]) for r in final]
    day = datetime.fromisoformat(date).replace(tzinfo=UTC)
    period = reporting.recap(reporting.totals(rows, day, day + timedelta(days=1)))
    groups = []
    for reason, name in (("crossed", "A · Crossed"), ("forecast", "B · Forecast")):
        part = [r for r in final if r["reason"] == reason]
        decided = [float(r["payout"]) for r in part if float(r["payout"]) in (0, 1)]
        hits = f"{int(sum(decided))}/{len(decided)}" if decided else "—"
        net = sum(float(r["pnl"]) for r in part)
        groups.append(f"{name} · wins {hits} · ${net:+.2f}")
    return (
        f"📊 Weather paper · {date} UTC\n"
        f"{period}\n\nAll time through latest scan\n"
        f"Total ${sum(profits):+,.2f} net · {len(final)} settled · wins {rate}\n"
        f"Avg entry {avg} · worst ${min([0] + profits):,.2f}\n{groups[0]}\n{groups[1]}\n{health}"
    )


def telegram(message, attachment=None):
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    chat = os.environ["TELEGRAM_CHAT_ID"]
    if not token or not chat:
        raise RuntimeError("Configure both Telegram secrets")
    if attachment is None:
        method = "sendMessage"
        mime = "application/json"
        body = json.dumps(
            {
                "chat_id": chat,
                "text": message,
                "link_preview_options": {"is_disabled": True},
            }
        ).encode()
    else:
        filename, content = attachment
        method = "sendDocument"
        boundary = "weather" + secrets.token_hex(16)
        mime = "multipart/form-data; boundary=" + boundary
        data = io.BytesIO()
        for key, value in [("chat_id", chat.strip()), ("caption", message)]:
            data.write(
                f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'.encode()
            )
        data.write(
            f'--{boundary}\r\nContent-Disposition: form-data; name="document"; filename="{filename}"\r\nContent-Type: text/csv; charset=utf-8\r\n\r\n'.encode()
        )
        data.write(content)
        data.write(f"\r\n--{boundary}--\r\n".encode())
        body = data.getvalue()
    try:
        request = urllib.request.Request(
            f"https://api.telegram.org/bot{token.strip()}/{method}",
            body,
            {"Content-Type": mime},
        )
        with urllib.request.urlopen(request, timeout=15) as response:
            if not json.load(response)["ok"]:
                raise ValueError()
    except Exception:  # noqa: BLE001 - suppress token-bearing URLs in all failures
        raise RuntimeError(
            "Telegram delivery failed. Check secrets and chat access."
        ) from None


def save(path, rows, state):
    path.mkdir(exist_ok=True, parents=True)
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=FIELDS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    for name, content in [
        ("ledger.csv", stream.getvalue()),
        ("summary.json", json.dumps(state, indent=2) + "\n"),
    ]:
        tmp = path / (name + ".tmp")
        tmp.write_text(content, encoding="utf8")
        tmp.replace(path / name)


def load(path):
    ledger = path / "ledger.csv"
    status = path / "summary.json"
    rows = []
    if ledger.exists():
        with ledger.open(encoding="utf8", newline="") as stream:
            reader = csv.DictReader(stream)
            if reader.fieldnames not in (FIELDS, V2_FIELDS, OLD_FIELDS):
                raise ValueError("Unrecognized CSV header")
            rows = list(reader)
            for row in rows:
                row.setdefault("cached_forecast_at", "")
            if reader.fieldnames == OLD_FIELDS:
                for row in rows:
                    row.update({k: "" for k in FIELDS if k not in row})
                    row["version"] = "1"
    state = json.loads(status.read_text()) if status.exists() else {}
    return rows, state


def deliver(path, rows, state):
    pending = [r for r in rows if not r["sent"]]
    for r in pending:
        telegram(card(r))
        r["sent"] = datetime.now(UTC).isoformat()
        save(path, rows, state)
        time.sleep(1.1)
    if state.get("pending"):
        telegram(state["pending"])
        state.pop("pending")
        save(path, rows, state)
        if state.get("document"):
            time.sleep(1.1)
    if state.get("document"):
        spec = state["document"]
        filename, content, caption = reporting.weekly(rows, spec, state["trial_start"])
        telegram(caption, (filename, content))
        state["week_start"] = spec["start"] if spec["initial"] else spec["end"][:10]
        state.pop("document")
        save(path, rows, state)
        print("Telegram accepted", filename)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "mode",
        choices=["dry-run", "paper", "queue", "deliver"],
        nargs="?",
        default="dry-run",
    )
    parser.add_argument("--data", type=Path, default=Path("data"))
    args = parser.parse_args()
    rows, state = load(args.data)
    if args.mode == "deliver":
        deliver(args.data, rows, state)
        return
    before = len(rows)
    start = state.setdefault("trial_start", datetime.now(UTC).isoformat())
    samples = performance.load(args.data)
    report = {}
    cache_path = args.data / "forecast-cache.json"
    cache = weather.read_cache(cache_path)
    health = scan(rows, Config.env(), samples, report, cache)
    today = datetime.now(UTC).date()
    date = (today - timedelta(days=1)).isoformat()
    recap = summary(rows, date, health)
    if args.mode != "queue":
        for row in rows[before:]:
            print(card(row))
            row["sent"] = "console"
        print(recap)
    if args.mode == "dry-run":
        return
    if state.get("day") != today.isoformat() and not state.get("pending"):
        if state.get("day") and args.mode == "queue":
            state["pending"] = recap
        state["day"] = today.isoformat()
    if args.mode == "queue":
        reporting.queue_week(state, datetime.now(UTC))
    performance.save(args.data, rows, samples, start)
    performance.save_decisions(args.data, report["decisions"], today)
    weather.write_cache(cache_path, cache)
    (args.data / "coverage.md").write_text(report["coverage"], encoding="utf8")
    save(args.data, rows, state)


if __name__ == "__main__":
    main()
