"""UTC reporting for the simulated ledger. No credentials in the report or state."""

import csv
import io
from datetime import UTC, date, datetime, timedelta

DAY = timedelta(days=1)
WEEK = 7 * DAY


def totals(rows, start, end):
    """Use [start, end) timestamps, including only results known by the cutoff."""
    active = [r for r in rows if datetime.fromisoformat(r["entered"]) < end]
    opened = [r for r in active if datetime.fromisoformat(r["entered"]) >= start]
    pending = [
        r
        for r in active
        if not r["settled"] or datetime.fromisoformat(r["settled"]) >= end
    ]
    settled = [
        r
        for r in active
        if r["settled"] and start <= datetime.fromisoformat(r["settled"]) < end
    ]
    wins = sum(float(r["payout"]) == 1 for r in settled)
    losses = sum(float(r["payout"]) == 0 for r in settled)
    decisions = wins + losses

    def cost(r):
        return float(r["shares"]) * float(r["price"]) + float(r["fee"])

    return {
        "New setups": len(opened),
        "A observed": sum(r["reason"] == "crossed" for r in opened),
        "B forecast": sum(r["reason"] == "forecast" for r in opened),
        "New cost incl fees USD": f"{sum(map(cost, opened)):.4f}",
        "New fees USD": f"{sum(float(r['fee']) for r in opened):.5f}",
        "Settled": len(settled),
        "Wins": wins,
        "Losses": losses,
        "Split": len(settled) - decisions,
        "Win rate": f"{wins / decisions:.1%}" if decisions else "",
        "Realized net USD": f"{sum(float(r['pnl']) for r in settled):.4f}",
        "Open at cutoff": len(pending),
        "Open cost USD": f"{sum(map(cost, pending)):.4f}",
    }


def recap(t):
    return (
        f"{t['New setups']} new paper bets · A observed {t['A observed']} · B forecast {t['B forecast']}\n"
        f"{t['Settled']} settled · {t['Wins']} wins · {t['Losses']} losses · {t['Split']} split\n"
        f"Win rate {t['Win rate'] or '—'} · net ${float(t['Realized net USD']):+,.2f} · {t['Open at cutoff']} open"
    )


def midnight(day):
    return datetime.combine(day, datetime.min.time(), tzinfo=UTC)


def queue_week(state, now):
    """Queue an initial snapshot, then completed calendar weeks. Retry the oldest first."""
    if state.get("document"):
        return
    monday = now.date() - timedelta(days=now.weekday())
    if "week_start" not in state:
        state["document"] = {
            "start": monday.isoformat(),
            "end": now.isoformat(),
            "initial": True,
        }
    else:
        start = date.fromisoformat(state["week_start"])
        if start < monday:
            state["document"] = {
                "start": start.isoformat(),
                "end": midnight(start + WEEK).isoformat(),
                "initial": False,
            }


def weekly(rows, spec, trial_start):
    start = date.fromisoformat(spec["start"])
    end = datetime.fromisoformat(spec["end"])
    since = max(midnight(start), datetime.fromisoformat(trial_start))
    title = (
        "Weather paper · week to date"
        if spec["initial"]
        else "Weather paper · weekly ledger"
    )
    stream = io.StringIO(newline="")
    total = totals(rows, midnight(start), end)
    writer = csv.writer(stream)
    writer.writerow(["UTC date", "Coverage", *total])
    day = start
    while midnight(day) < end:
        left = midnight(day)
        right = min(end, left + DAY)
        if right <= since:
            writer.writerow([day.isoformat(), "Before trial", *([""] * len(total))])
        else:
            status = "Partial" if left < since or right < left + DAY else "In trial"
            writer.writerow(
                [day.isoformat(), status, *totals(rows, left, right).values()]
            )
        day += DAY
    writer.writerow(["Total", "Through cutoff", *total.values()])
    caption = (
        f"📒 {title}\n{since:%d %b %Y %H:%M} to {end:%d %b %Y %H:%M} UTC\n"
        + recap(total)
        + "\nNew bets count at entry. Wins, losses and net count at settlement.\n"
        "https://github.com/pierrenico19-beep/poly-weather/blob/main/data/ledger.csv"
    )
    kind = "snapshot" if spec["initial"] else "week"
    return (
        f"paper-{kind}-{start.isoformat()}.csv",
        stream.getvalue().encode("utf-8-sig"),
        caption,
    )
