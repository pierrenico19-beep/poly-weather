"""One bounded pass. Delivery is isolated from public data collection."""

import argparse
import csv
import json
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

from wallet_intel import paper, signals


def stats(rows):
    settled = [r for r in rows if r["status"] == "settled"]
    pnl = [float(r["pnl"]) for r in settled]
    cost = sum(float(r["shares"]) * float(r["ask"]) + float(r["fee"]) for r in settled)
    opened = sum(r["status"] == "open" for r in rows)
    passed = len(rows) - opened - len(pnl)
    if not pnl:
        return f"{opened} open · {passed} skipped · 0 settled"
    return (
        f"{opened} open · {passed} skipped · {len(pnl)} settled · "
        f"{sum(v > 0 for v in pnl) / len(pnl):.1%} profitable · net ${sum(pnl):+.2f} · "
        f"ROI {sum(pnl) / cost:+.1%} · ex best ${sum(pnl) - max(pnl):+.2f} · worst ${min(pnl):+.2f}"
    )


def recap(rows, state):
    attempts = [r for r in rows if r.get("later_status")]
    later = [float(r["later_pnl"]) for r in attempts if r.get("later_pnl", "") != ""]
    follow = f"After Telegram · {sum(r['later_status'] == 'filled' for r in attempts)}/{len(attempts)} still fillable · {len(later)} settled · net ${sum(later):+.2f}"
    return "\n".join(
        ["Wallet study · paper only", stats(rows), follow]
        + [
            label + " — " + stats([r for r in rows if r["signal"] == label])
            for label in paper.LABELS
        ]
    )


def save(path, rows, state):
    path.mkdir(parents=True, exist_ok=True)
    with (path / "ledger.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=paper.FIELDS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    (path / "state.json").write_text(json.dumps(state, indent=2) + "\n")
    (path / "results.md").write_text(
        "# Public trade study\n\n"
        f"Entries from {state['start']} until {state['stop']} UTC. Last active scan day {state['day']}.\n\n"
        + recap(rows, state).replace("\n", "\n\n")
        + "\n\nROI covers settled entry costs including fees. Ex best removes the single best settled event. "
        "Unsettled risk is excluded. A positive total alone cannot demonstrate an edge.\n\n"
        "[Method and limitations](../../wallet_intel/README.md) · [CSV](ledger.csv)\n"
    )


def deliver(path, rows, state):
    from scanner import telegram

    for r in rows:
        if r["notice"] != "queued":
            continue
        if datetime.now(UTC) - datetime.fromisoformat(r["checked_at"]) > timedelta(
            minutes=5
        ):
            r["notice"] = "expired"
        else:
            telegram(paper.card(r))
            r["notice"] = datetime.now(UTC).isoformat()
        save(path, rows, state)
        time.sleep(1.1)
    if state.get("pending"):
        telegram(
            state["pending"] + "\n" + recap(rows, state),
            ("wallet-paper.csv", (path / "ledger.csv").read_bytes()),
        )
        state.pop("pending")
        save(path, rows, state)


def run(path, mode):
    now = datetime.now(UTC).replace(microsecond=0)
    if (path / "state.json").exists():
        state = json.loads((path / "state.json").read_text())
        with (path / "ledger.csv").open(newline="") as f:
            rows = list(csv.DictReader(f))
    else:
        if mode == "deliver" or (path / "ledger.csv").exists():
            raise RuntimeError("Incomplete study state")
        rows = []
        state = {
            "start": now.isoformat(),
            "stop": (now + timedelta(days=90)).isoformat(),
            "week": 0,
        }
    if mode == "deliver":
        deliver(path, rows, state)
        return
    start = datetime.fromisoformat(state["start"])
    stop = datetime.fromisoformat(state["stop"])
    paper.follow_up(rows, now)
    paper.settle(rows, now)
    if now < stop:
        ideas, coverage = signals.discover()
        print("Rolling 30-minute sample", coverage, flush=True)
        if coverage["screened"] and coverage.get("failed", 0) == coverage["screened"]:
            raise RuntimeError("All public profile checks failed")
        if datetime.now(UTC) + timedelta(seconds=paper.DELAY) < stop:
            paper.enter(rows, ideas, mode == "queue", stop)
        if state.get("day") != now.date().isoformat():
            state.update(day=now.date().isoformat(), first_scan_sample=coverage)
    week = min(12, (now - start).days // 7)
    title = ""
    if not state.get("started"):
        title = "90-day observation started · weekly CSV enabled"
        state["started"] = True
    elif now >= stop and not state.get("ended"):
        title = "Day 90 · entries closed"
        state["ended"] = True
    elif week > state["week"] and now < stop:
        title = f"Week {week} · cumulative results"
    state["week"] = week
    if (
        now >= stop
        and not any(r["status"] == "open" for r in rows)
        and not state.get("final")
    ):
        title = "Trial complete · all entries graded"
        state["final"] = True
    if title and mode == "queue":
        state["pending"] = title
    print(recap(rows, state))
    save(path, rows, state)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["paper", "queue", "deliver"])
    parser.add_argument("--data", type=Path, default=Path("local-data/wallet"))
    args = parser.parse_args()
    run(args.data, args.mode)
