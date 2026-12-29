# Poly Weather

A Python 3.11+ scanner for daily high and low temperature contracts. It reads public markets, sends Telegram cards and records simulated NO buys. There is no exchange authentication, wallet integration, signer, order submission or live mode. The only Polymarket POST reads batches of books. No pip dependencies on Linux or macOS with an IANA time zone database.

**Read the [account audit](docs/strategy-analysis.md) first.** In the December 29 snapshot only 26 of 2,534 temperature markets started with a NO buy at 75–83¢. Six also began from 16:00 local. Five won, yet their actual combined P&L was **−$211.63** with the trader’s sizing and sales. This is a prospective paper experiment. At 80¢ a single loss wipes out four 20¢ wins before fees. True win rate, fill quality and correlated weather errors determine profitability.

## Try it locally

From this directory on macOS or Linux, run

```bash
python3 -m unittest -q
python3 scanner.py dry-run
python3 scanner.py paper --data local-data
```

Dry runs print hypothetical cards without writing or notifying. Paper runs save a CSV and use the console as delivery. Repeat with the same directory to update results. A zero-setup run is expected. Run `python3 research.py` separately to refresh the audit from the public profile. It does not change the scanner or its thresholds.

## Free hosted setup

The public repository [pierrenico19-beep/poly-weather](https://github.com/pierrenico19-beep/poly-weather/actions) starts in paper mode. It records setups in the ledger and logs cards in Actions until both Telegram secrets are present. Telegram then starts on the next run. Prior console entries stay in the ledger without triggering a backlog. Set the Actions variable `SCANNER_ENABLED` to `false` to pause. Other repositories require explicit activation.

1. Create a Telegram bot in [BotFather](https://t.me/BotFather) with `/newbot`. Open its chat, tap Start and send it a message. To find the chat ID on a Mac, use the local command below before enabling the workflow. It prompts privately and prints only chat IDs. Keep the token out of repository files, issues and shell history.
2. From a fresh extracted archive, install [GitHub CLI](https://cli.github.com/) and Git, then run `bash publish.sh`. This prompts before creating a **public** GitHub project and asks for both Telegram secrets. GitHub login must permit pushing workflows. If already published, skip the script and use the manual configuration below.
3. In GitHub → Settings → Secrets and variables → Actions, check repository secrets `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID`. For a copy or to resume after pausing, set repository **variable** `SCANNER_ENABLED` to `true` last. The script does this when both secrets are set. Allow the workflow to commit the two state files on the default branch. No personal access token is needed in Actions.
4. In Actions → Weather paper scanner choose Run workflow on the default branch. Inspect the log for book and station coverage. Watch for the first recap after the next UTC midnight. No test message is sent. To pause, set `SCANNER_ENABLED` to `false`.

```bash
python3 - <<'PY'
from getpass import getpass
from urllib.request import urlopen
import json
try:
    with urlopen("https://api.telegram.org/bot" + getpass("Bot token: ") + "/getUpdates",timeout=10) as r:
        print({x["message"]["chat"]["id"] for x in json.load(r)["result"] if "message" in x})
except Exception:
    print("Check the token, send the bot a message and try again.")
PY
```

The strategy, paper CSV, pending card fields and Actions logs are public. Telegram credentials stay in Actions secrets. Use only a trusted branch, review workflow changes, and restrict write access. If you need privacy, run locally. The hosted job refuses private repos because 96 runs/day exceed the included minutes of GitHub Free. [Standard hosted Linux runs in public repos are free](https://docs.github.com/en/actions/concepts/billing-and-usage). No paid APIs, artifact storage or external databases. Uses [Open-Meteo](https://open-meteo.com/en/terms) for personal noncommercial evaluation only. Forecast data © Open-Meteo contributors, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

The schedule is 07, 22, 37 and 52 minutes past each UTC hour, avoiding the top of the hour. Each city enters and leaves the window in its own IANA time zone. [Scheduled runs can be delayed or dropped](https://docs.github.com/en/actions/how-tos/troubleshoot-workflows). Check Actions after prolonged inactivity. Concurrency is serialized. Only changed state is committed. There is no heartbeat notification.

## When a card qualifies

[Gamma](https://docs.polymarket.com/market-data/overview) keyset pagination enumerates active daily-temperature events. Each orderable binary bucket maps to its NO token by outcome label. The scanner fetches [CLOB books](https://docs.polymarket.com/api-reference/market-data/get-order-books-request-body) in batches, uses the cheapest sell offer and sums only size at that exact price. A market with no ask, stale book, insufficient depth, unknown fee schedule or minimum size above the paper size is skipped. No midpoint fills, no averaging down and no duplicate entry per condition.

| Environment or Actions variable | Default | Meaning |
|---|---:|---|
| START_HOUR | 16 | Local hour through the end of the target day |
| BUFFER_C | 2 | Extra margin from the bucket edge, 3.6°F at default |
| MIN_NO | 0.75 | Lowest NO ask inclusive |
| MAX_NO | 0.83 | Highest NO ask inclusive |
| PAPER_SHARES | 10 | Fixed whole shares per paper entry |

[Open-Meteo hourly temperatures](https://open-meteo.com/en/docs) are model estimates, including past hours. **Actual observations** come from routine [Aviation Weather Center METARs](https://aviationweather.gov/data/api/) for the airport specified in the market rules. A valid T remark takes precedence over the whole-degree group. Special reports are ignored. Local day boundaries account for daylight saving. A station with a gap over two hours, last observation over 90 minutes old, missing forecast or unrecognized rules is skipped. Hong Kong uses the [Observatory’s provisional daily extrema](https://data.gov.hk/en-data/dataset/hk-hko-rss-max-and-min-air-temp-since-midnight) with another 0.5°C margin because its final daily extract can differ. Unknown cities need an entry in zones.py before alerts.

**LOCKED** means one of these two conservative tests passed. It is a heuristic. The buffer is uncalibrated.

* **Crossed.** A recorded high already exceeds the bucket’s upper rounding edge by at least the buffer, or a recorded low is below its lower edge by at least the buffer. Further readings cannot undo the extreme. Source corrections still can.
* **Forecast.** For highs, the observed maximum, model maximum so far and forecast maximum must all be at least the buffer below the lower edge. For lows, all three minima must be at least the buffer above the upper edge. The hourly envelope includes the current hour and brackets local midnight. Weather surprises remain possible.

For a 25°C high bucket the edges are 24.5°C and 25.5°C. A measured 27.5°C qualifies as crossed. To qualify from below, all three maxima must be at most 22.5°C. Two-degree Fahrenheit bins and open-ended tails use the same edge rule. The card shows the relevant edge, the measured extreme, the remaining forecast extreme and the entry-time estimate of hours to resolution. Routine-report markets are estimated at local midnight through the next hour. Hong Kong shows a lower bound. The Gamma endDate can precede the end of the measurement day. Actual publication, challenges and settlement can take longer.

## Ledger and delivery

`data/ledger.csv` has one row per alerted condition. It records entry and observation timestamps, the local cutoff, weather evidence, NO quote, depth, fee and eventual payout. The [taker fee](https://docs.polymarket.com/trading/fees) is shares × market rate × price × (1 − price), rounded to five decimals for the supported exponent of 1. Break-even = price + fee / shares. At 80¢ and a 1% rate that is 80.16%. On 10 shares a win earns $1.984 and a loss costs $8.016. Paper fills assume immediate access to displayed size. Latency and competition can make this optimistic.

Only a closed Gamma market with resolved status and final prices settles. A blank P&L is pending. Net P&L = shares × (NO payout − entry price) − fee. A 50/50 payout counts toward P&L but is excluded from binary win rate. The recap uses the prior UTC day’s entries and newly recorded settlements. It also reports all-time settled net P&L, binary wins / decisions, unweighted mean entry across settled positions, worst single net loss, open count and latest scan coverage. Open positions contribute no unrealized P&L.

`queue` saves entries and a daily recap in the CSV and `data/summary.json`. The workflow commits before `deliver` contacts Telegram. The first run initializes the UTC date. Subsequent date changes enqueue one recap even on quiet days. Unsent cards retry with their original timestamp. An interruption between Telegram acceptance and saving receipts can repeat a message. The unique condition ID keeps the paper position single. No message is sent when there is no new setup, pending retry or daily recap.
