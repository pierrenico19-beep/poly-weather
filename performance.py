"""Freeze the first event prediction, then compare it to resolved buckets."""

import csv
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from statistics import mean

import markets
import weather

FIELDS = [
    "event",
    "station",
    "captured",
    "cutoff",
    "kind",
    "observed_c",
    *weather.MODELS,
    "winner",
    "checked",
]
BANDS = ("Under 70¢", "70 to <75¢", "75 to 83¢", "Over 83 to <90¢", "90¢ and up")


def band(price):
    return BANDS[
        0
        if price < 0.70
        else 1
        if price < 0.75
        else 2
        if price <= 0.83
        else 3
        if price < 0.90
        else 4
    ]


def record(samples, event, loc, obs, now):
    code, _, midnight, high = loc
    if now >= midnight or code == "HKO" or event["slug"] in samples:
        return
    extreme = max if high else min
    samples[event["slug"]] = {
        "event": event["slug"],
        "station": code,
        "captured": now.isoformat(),
        "cutoff": midnight.isoformat(),
        "kind": "HIGH" if high else "LOW",
        "observed_c": str(extreme(obs.observed)),
        **{k: str(v) for k, v in weather.extremes(obs, high).items()},
        "winner": "",
        "checked": "",
    }


def winner(event):
    if not event.get("closed") or not event.get("markets"):
        return None
    won = []
    for m in event["markets"]:
        no = markets.payout(m)
        if no not in (0, 1):
            return None
        if no == 0:
            weather.bounds(m["groupItemTitle"])
            won.append(m["groupItemTitle"])
    return won[0] if len(won) == 1 else None


def resolve(samples, now):
    def due(r):
        cutoff = datetime.fromisoformat(r["cutoff"])
        return (
            not r["winner"]
            and now >= cutoff + timedelta(hours=1)
            and (
                not r["checked"]
                or now - datetime.fromisoformat(r["checked"]) >= timedelta(hours=4)
            )
        )

    pending = sorted(
        (r for r in samples.values() if due(r)), key=lambda r: r["checked"]
    )

    def check(row):
        row["checked"] = now.isoformat()
        try:
            event = markets.get(markets.GAMMA + "/events/slug/" + row["event"])
            if event["slug"] == row["event"]:
                row["winner"] = winner(event) or ""
        except (ValueError, KeyError, TypeError, OSError) as e:
            print("Validation pending", row["event"], type(e).__name__)

    with ThreadPoolExecutor(4) as pool:
        list(pool.map(check, pending[:8]))


def correct(row, model):
    lo, hi, unit = weather.bounds(row["winner"])
    extreme = max if row["kind"] == "HIGH" else min
    prediction = extreme(float(row["observed_c"]), float(row[model]))
    if unit == "F":
        prediction = round(prediction * 1.8 + 32, 6)
    return lo <= prediction < hi


def stats(group):
    done = [r for r in group if r["pnl"]]
    binary = [r for r in done if float(r["payout"]) in (0, 1)]
    wins = sum(float(r["payout"]) == 1 for r in binary)
    rate = f"{wins}/{len(binary)} ({wins / len(binary):.1%})" if binary else "—"

    def cost(r):
        return float(r["price"]) + float(r["fee"]) / float(r["shares"])

    be = f"{mean(cost(r) for r in binary):.2%}" if binary else "—"
    pnl = [float(r["pnl"]) for r in done]
    capital = sum(cost(r) * float(r["shares"]) for r in done)
    roi = f"{sum(pnl) / capital:+.2%}" if capital else "—"
    return f"{len(group) - len(done)} | {len(done)} | {rate} | {be} | ${sum(pnl):+.2f} | {roi} | ${min([0] + pnl):.2f}"


def report(rows, samples, start):
    start = datetime.fromisoformat(start)
    end = start + timedelta(days=90)
    trial = [r for r in rows if start <= datetime.fromisoformat(r["entered"]) < end]
    forecasts = [
        r
        for r in samples.values()
        if start <= datetime.fromisoformat(r["captured"]) < end
    ]
    lines = [
        "# 90-day paper trial",
        "",
        f"Entries from {start:%Y-%m-%d %H:%M} UTC until {end:%Y-%m-%d %H:%M} UTC (exclusive). Open trades continue to settle.",
        "",
        "Each condition is counted once under its first eligible signal. Net returns include modeled fees. Break-even is the mean cost per share across binary settlements. ROI uses settled entry costs.",
        "",
        "| Group | Open | Settled | NO wins | Mean break-even | Net | ROI | Worst |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for key, name in [
        (None, "All"),
        ("crossed", "A · Observed crossing"),
        ("forecast", "B · Four-model forecast"),
    ]:
        group = [r for r in trial if not key or r["reason"] == key]
        lines.append(f"| **{name}** | {stats(group)} |")
        for label in BANDS:
            sub = [r for r in group if band(float(r["price"])) == label]
            if sub or (not key and label != BANDS[-1]):
                lines.append(f"| {name.split()[0]} · {label} | {stats(sub)} |")
    grades = [r for r in forecasts if r["winner"]]
    lines.extend(
        [
            "",
            "## Forecast checks",
            "",
            f"{len(grades)} of {len(forecasts)} station events graded. The first snapshot per event is frozen even when no trade qualifies. Each estimate combines the observed extreme with that model’s remaining forecast. Scores measure the exact winning bucket, independently of price.",
            "",
            "| Model | High hits | Low hits | Combined |",
            "|---|---:|---:|---:|",
        ]
    )
    for model in weather.MODELS:
        scores = []
        for kind in ("HIGH", "LOW", None):
            selected = [r for r in grades if not kind or r["kind"] == kind]
            n = sum(correct(r, model) for r in selected)
            scores.append(
                f"{n}/{len(selected)} ({n / len(selected):.1%})" if selected else "—"
            )
        lines.append("| " + model + " | " + " | ".join(scores) + " |")
    lines.extend(
        [
            "",
            "Models share inputs. Several contracts can reflect one weather event. Small samples and correlated outcomes can make the observed win rate misleading.",
            "",
            "[Paper ledger](ledger.csv) · [Forecast snapshots in °C](forecasts.csv) · [Method](../README.md)",
            "",
        ]
    )
    return "\n".join(lines)


def load(path):
    file = path / "forecasts.csv"
    if not file.exists():
        return {}
    with file.open(encoding="utf8", newline="") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != FIELDS:
            raise ValueError("Unknown forecast schema")
        return {r["event"]: r for r in reader}


def save(path, rows, samples, start):
    path.mkdir(exist_ok=True, parents=True)
    tmp = path / "forecasts.tmp"
    with tmp.open("w", encoding="utf8", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(samples.values())
    tmp.replace(path / "forecasts.csv")
    tmp = path / "trial.tmp"
    tmp.write_text(report(rows, samples, start), encoding="utf8")
    tmp.replace(path / "trial.md")
