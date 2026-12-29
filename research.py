"""Audit a public profile. No account login, SDK or signing."""

import argparse
import json
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from public import DATA, GAMMA, get

NAME = "littlebitbadboy"


def history(route, user, **filters):
    params = dict(user=user, limit=500, **filters)
    rows, seen = [], set()
    while True:
        reply = get(DATA + "/" + route, **params)
        rows.extend(reply["data"])
        page = reply["pagination"]
        if not page["has_more"]:
            return rows
        cursor = page.get("next_cursor")
        if not cursor or cursor in seen:
            raise RuntimeError("Incomplete history")
        seen.add(cursor)
        params = dict(user=user, limit=500, cursor=cursor, **filters)


def download():
    matches = get(GAMMA + "/public-search", q=NAME, search_profiles="true")["profiles"]
    (user,) = {
        p["proxyWallet"] for p in matches if p.get("name", "").casefold() == NAME
    }
    with ThreadPoolExecutor(3) as pool:
        trades = pool.submit(history, "activity", user, type="TRADE")
        closed = pool.submit(history, "positions", user, status="CLOSED")
        opened = pool.submit(history, "positions", user)
        stats = get(DATA + "/user-stats", user=user)["data"]
        return {
            "user": user,
            "stats": stats,
            "trades": trades.result(),
            "closed": closed.result(),
            "opened": opened.result(),
            "retrieved": datetime.now(UTC).isoformat(),
        }


def payouts(snapshot):
    ids = sorted({t["condition_id"] for t in snapshot["trades"]})

    def batch(chunk):
        rows = get(
            GAMMA + "/markets/keyset",
            condition_ids=chunk,
            limit=len(chunk),
            closed="true",
        )["markets"]
        result = {}
        for row in rows:
            if row["conditionId"] not in chunk:
                raise ValueError("Unexpected market")
            if (
                row.get("resolutionStatus") or row.get("umaResolutionStatus")
            ) == "resolved" and row["closed"]:
                result[row["conditionId"]] = dict(
                    zip(
                        json.loads(row["outcomes"]),
                        map(float, json.loads(row["outcomePrices"])),
                        strict=True,
                    )
                )
        return result

    with ThreadPoolExecutor(4) as pool:
        return {
            k: v
            for part in pool.map(
                batch, [ids[i : i + 50] for i in range(0, len(ids), 50)]
            )
            for k, v in part.items()
        }


def analyze(a):
    from zones import DAILY, ZONES

    groups, positions = defaultdict(list), defaultdict(list)
    for t in sorted(a["trades"], key=lambda t: t["timestamp"]):
        groups[t["condition_id"]].append(t)
    for p in a["closed"] + a["opened"]:
        positions[p["condition_id"]].append(p)
    cohorts = defaultdict(list)
    hours, same_day = Counter(), Counter()
    timing = Counter()
    for cid, trades in groups.items():
        buys = [t for t in trades if t["side"] == "BUY"]
        if not buys:
            continue
        first = buys[0]
        kind = DAILY.fullmatch(first["event_slug"])
        price = first["price"]
        paid = sum(t["price"] * t["size"] for t in buys)
        size = sum(t["size"] for t in buys)
        pos = positions[cid]
        pnl = (
            sum(p["total_pnl"] for p in pos)
            if pos and all(p["status"] in ("CLOSED", "REDEEMABLE") for p in pos)
            else None
        )
        payout = a["payouts"].get(cid, {}).get(first["outcome"])
        row = {
            "pnl": pnl,
            "entry": price,
            "paid": paid,
            "size": size,
            "title": first["title"],
            "exit": any(t["side"] == "SELL" for t in trades),
            "payout": payout,
        }
        cohorts["All"].append(row)
        if not kind:
            continue
        cohorts["Daily temperature"].append(row)
        if kind[2] in ZONES:
            timing[
                datetime.fromtimestamp(
                    first["timestamp"], ZoneInfo(ZONES[kind[2]])
                ).hour
            ] += 1
        if first["outcome"] != "No":
            continue
        cohorts["NO first"].append(row)
        if kind[2] in ZONES and 0 < price < 0.90:
            local = datetime.fromtimestamp(first["timestamp"], ZoneInfo(ZONES[kind[2]]))
            if (
                local.hour >= 16
                and local.date() == datetime.strptime(kind[3], "%B-%d-%Y").date()
            ):
                cohorts["V2 · Late NO below 90¢"].append(row)
        if not 0.75 <= price <= 0.83:
            continue
        cohorts["NO 75–83¢"].append(row)
        city = kind[2]
        if city in ZONES:
            local = datetime.fromtimestamp(first["timestamp"], ZoneInfo(ZONES[city]))
            hours[local.hour] += 1
            if local.date() == datetime.strptime(kind[3], "%B-%d-%Y").date():
                same_day[local.hour] += 1
                if local.hour >= 16:
                    cohorts["Band on event day from 16h"].append(row)
    return cohorts, hours, same_day, timing


def table(cohorts):
    out = [
        "| First buy cohort | Markets | Any sell | Mean first | Buy VWAP | Final P&L count | Profitable | Net sum | Per final | Worst | Held wins / binary outcomes |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for label, rows in cohorts.items():
        n = len(rows)
        pnl = [x["pnl"] for x in rows if x["pnl"] is not None]
        wins = [x["payout"] for x in rows if x["payout"] in (0, 1)]
        profit = (
            f"{sum(x > 0 for x in pnl) / len(pnl):.2%} | ${sum(pnl):,.2f} | "
            f"${sum(pnl) / len(pnl):.2f} | ${min(pnl):,.2f}"
            if pnl
            else "— | — | — | —"
        )
        hit = (
            f"{int(sum(wins))}/{len(wins)} ({sum(wins) / len(wins):.2%})"
            if wins
            else "—"
        )
        out.append(
            f"| {label} | {n} | {sum(x['exit'] for x in rows)} | "
            f"{100 * sum(x['entry'] for x in rows) / n:.2f}¢ | "
            f"{100 * sum(x['paid'] for x in rows) / sum(x['size'] for x in rows):.2f}¢ | "
            f"{len(pnl)} | {profit} | {hit} |"
        )
    return "\n".join(out)


def report(a):
    cohorts, hours, same, timing = analyze(a)
    stats = a["stats"]
    pnl = stats["all_time_pnl"]
    weather = cohorts["Daily temperature"]
    worst = min((x for x in weather if x["pnl"] is not None), key=lambda x: x["pnl"])
    band = cohorts["NO 75–83¢"]
    late = cohorts["Band on event day from 16h"]
    held = [x for x in late if x["payout"] in (0, 1)]
    gross = sum(10 * (x["payout"] - x["entry"]) for x in held)
    from performance import BANDS
    from performance import band as price_band

    wide = cohorts["V2 · Late NO below 90¢"]
    breakdown = []
    for label in [*BANDS[:-1], "Overall"]:
        group = [
            x for x in wide if label == "Overall" or price_band(x["entry"]) == label
        ]
        settled = [x for x in group if x["payout"] in (0, 1)]
        net = sum(
            10 * (x["payout"] - x["entry"])
            - round(10 * 0.01 * x["entry"] * (1 - x["entry"]), 5)
            for x in settled
        )
        breakdown.append(
            f"| {label} | {len(group)} | {sum(int(x['payout']) for x in settled)}/{len(settled)} | ${net:+.2f} |"
        )
    wide_table = "\n".join(breakdown)
    first = datetime.fromtimestamp(min(t["timestamp"] for t in a["trades"]), UTC)
    histogram = "\n".join(
        f"| {i:02} | {timing[i]} | {hours[i]} | {same[i]} |" for i in range(24)
    )
    ids = {t["condition_id"] for t in a["trades"]}
    missing = ids - {p["condition_id"] for p in a["closed"] + a["opened"]}
    return f"""# LittleBitBadBoy · public trade audit

Snapshot {a["retrieved"]}. First fill {first.isoformat()}. [Profile](https://polymarket.com/@LittleBitBadBoy) matched by exact username, public identifier `{a["user"]}`.

## What the claim gets right

The reference describes roughly 2,534 markets and $12.3k profit from March 2026.
The [profile stats]({DATA}/user-stats?user={a["user"]}) show {stats["trades"]:,} markets, ${pnl["trade_pnl"]:,.2f} gross trade P&L,
${pnl["fees_paid"]:,.2f} signed net fees and ${pnl["position_pnl"]:,.2f} position P&L including ${pnl["unrealized_pnl"]:,.2f} unrealized.
Economic P&L including other income is ${pnl["economic_pnl"]:,.2f}. The headline resembles gross profit. Interpreting it as net profit from late NO trades overstates the evidence.

{table(cohorts)}

The biggest finalized weather loss was ${worst["pnl"]:,.2f} on “{worst["title"]}”.
Only {len(band)} of {len(weather):,} weather markets ({len(band) / len(weather):.2%}) began with a NO at 75–83¢.
Only {len(late)} also began at or after 16:00 on the event date. Their actual combined result was ${sum(x["pnl"] or 0 for x in late):,.2f}. Position sizes differ and early sales matter.
Buying exactly 10 shares at each first price and holding the {len(held)} late binary outcomes would have returned ${gross:+.2f} in total before fees and slippage. The historical fills do not prove 10 shares were available at those prices.

The pattern explains very little of the account’s activity. We cannot verify historical locks without contemporaneous weather forecasts and books.

## Extension for the under-90¢ trial

Same first-buy rule, same local event day, 16:00 onward. This illustration assumes a flat ten shares held to resolution at each first price, with the current 1% weather fee coefficient applied to every entry. Actual fees and displayed size at the time may differ. The table above reports the account’s actual results separately.

| NO ask proxy | First entries | Held wins / settled | Simulated net |
|---|---:|---:|---:|
{wide_table}

These entries were selected by a trader. They cannot tell us how often a four-model signal would have been right. Results by price are exploratory and depend on very few outcomes. See the [prospective paper trial](../data/trial.md) for actual scanner results.

## Counting rules

* [Data API v2](https://docs.polymarket.com/migrate/data-api-v1-to-v2) activity with type TRADE, positions with status CLOSED plus the default open and redeemable list, all cursor pages. {len(a["trades"]):,} trade records across {len(ids):,} condition IDs. A condition means one binary bucket. The stats snapshot reports {pnl["trade_count"]:,} fills. Endpoint totals can differ due to indexing, scope or timing. No rows were invented to reconcile them.
* Group by condition, classify by earliest BUY, retaining feed order for tied timestamps. Daily slugs include archived prefixes. Mean first is equal-weighted across markets. Buy VWAP weights every buy in that cohort by shares, including adds or opposite sides. Any sell counts markets with at least one sale.
* Sum total_pnl across both sides per condition, including unredeemed final losses. Exclude open positions and {len(missing)} conditions missing from position data. Profitable means strictly positive net P&L. The denominator for mean profit and hit rate is finalized conditions. Different cohorts overlap.
* Held wins use the first purchased side and independently query closed [Gamma markets]({GAMMA}/markets/keyset) with resolved status and binary payout. Missing or nonbinary results stay out. This measures direction, irrespective of exit price. It does not measure the scanner’s future accuracy.

## First entry by local clock hour

IANA station-city time including daylight saving. Unknown zone counts are {len(weather) - sum(timing.values())} overall and {len(band) - sum(hours.values())} in band.

| Hour | All weather | NO 75–83¢ | Band on target date |
|---:|---:|---:|---:|
{histogram}

## Initial defaults and risk

The original 75–83¢ hypothesis is tracked separately within the expanded range. Start at 16:00 local, the most frequent qualifying hour in the late window in the initial audit. Most band activity occurred earlier. Fix size at 10 shares to isolate accuracy from sizing. The 2°C buffer is a conservative test parameter, uncalibrated by this history.
At 80¢ one $0.80 loss wipes out four $0.20 wins before fees. Fees push the required win rate above 80%. Six late entries cannot establish an edge. Correlated buckets can lose together across a bad forecast.

Run `python3 research.py` to refresh this document. Use `--save /tmp/audit.json` to retain the source snapshot outside Git and `--load /tmp/audit.json` to replay it. Live totals will change.
"""


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--save", type=Path)
    parser.add_argument("--load", type=Path)
    args = parser.parse_args()
    snapshot = json.loads(args.load.read_text()) if args.load else download()
    if "payouts" not in snapshot:
        snapshot["payouts"] = payouts(snapshot)
    if args.save:
        args.save.write_text(json.dumps(snapshot))
    result = report(snapshot)
    Path("docs").mkdir(exist_ok=True)
    Path("docs/strategy-analysis.md").write_text(result)
    print(result)
