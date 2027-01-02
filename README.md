# Poly Weather

[Separate public wallet study](wallet_intel/README.md) · [Wallet paper results](data/wallet/results.md)

A Python 3.11+ scanner for daily high and low temperature contracts. It reads public markets, sends Telegram cards and records simulated NO buys. There is no exchange authentication, wallet integration, signer, order submission or live mode. The only Polymarket POST reads batches of books. No pip dependencies on Linux or macOS with an IANA time zone database.

**Read the [account audit](docs/strategy-analysis.md) first.** In the December 29 snapshot only 26 of 2,534 temperature markets started with a NO buy at 75–83¢. Six also began from 16:00 local. Five won, yet their actual combined P&L was **−$211.63** with the trader’s sizing and sales. This is a prospective paper experiment. At 80¢ a single loss wipes out four 20¢ wins before fees. True win rate, fill quality and correlated weather errors determine profitability.

## Live paper experiment

[City coverage](data/coverage.md) · [90-day scorecard](data/trial.md) · [Position ledger](data/ledger.csv) · [Forecast snapshots](data/forecasts.csv) · [Workflow runs](https://github.com/pierrenico19-beep/poly-weather/actions)

Versions 2 and 3 test any positive NO ask **strictly below 90¢**. There is no 70¢ floor. The original account had 18 wins across 19 late first buys in this wider range, assuming a hold to resolution. That small, manually selected group cannot validate this scanner. At 89¢ with a 1% fee coefficient a 10-share win earns about $1.09 while a loss costs $8.91. One loss erases more than eight wins. The fee-adjusted break-even rate is 89.10%. Price alone never triggers an alert.

The first hosted v2 scan starts a 90-day entry window. [The report](data/trial.md) separates observed crossings from four-model forecasts and splits entries by price. It keeps grading open positions after the entry window ends. The scanner continues running until paused. A position is assigned to its first qualifying signal only, even if the other rule qualifies later. Draw conclusions cautiously because outcomes in the same city and day can be correlated.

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
3. In GitHub → Settings → Secrets and variables → Actions, check repository secrets `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID`. For a copy or to resume after pausing, set repository **variable** `SCANNER_ENABLED` to `true` last. The script does this when both secrets are set. Allow the workflow to commit the state files on the default branch. No personal access token is needed in Actions.
4. In Actions → Weather paper scanner choose Run workflow on the default branch. Inspect the log for book and station coverage. Watch for the first recap after the next UTC midnight. The first Telegram-enabled scan sends an opening week-to-date CSV snapshot, including zero activity. To pause, set `SCANNER_ENABLED` to `false`.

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

The hosted deployment uses external workflow dispatch every 15 minutes for weather and every five minutes for the wallet study. Native GitHub schedules provide extra runs. Weather uses 07, 22, 37 and 52 minutes past each UTC hour. Each city enters and leaves the window in its own IANA time zone. [Scheduled runs can be delayed or dropped](https://docs.github.com/en/actions/how-tos/troubleshoot-workflows). Check Actions after prolonged inactivity. Concurrency is serialized per scanner. Only changed state is committed. There is no heartbeat notification.

## Which cities are covered?

Every scan merges paginated lists for daily-temperature, highest-temperature, lowest-temperature and weather. It deduplicates by event ID and fetches NO books for every orderable binary daily temperature bucket across dates, before applying the local window or price rule. The scope is daily city highs and lows. Rain, weekly averages and global climate markets have different rules. A market omitted from all four public lists cannot be guaranteed coverage.

[City coverage](data/coverage.md) shows each discovered city, high and low bucket counts, books returned, station, time zone and current eligibility. Future dates remain visible. Weather checks run on the target day once a city reaches its local start hour. If a catalogue fails, its count is marked unavailable and the others continue. The report updates when the underlying coverage changes. Skipped quotes and feed problems appear in Actions logs.

## When a card qualifies

[Gamma](https://docs.polymarket.com/market-data/overview) keyset pagination enumerates active daily-temperature events. Each orderable binary bucket maps to its NO token by outcome label. The scanner fetches [CLOB books](https://docs.polymarket.com/api-reference/market-data/get-order-books-request-body) in batches, uses the cheapest sell offer and sums only size at that exact price. A second book request at least one second later must confirm the same or a lower price with sufficient size. The paper entry uses this second snapshot. A market with no ask, stale book, insufficient depth, unknown fee schedule or minimum size above the paper size is skipped. No midpoint fills, no averaging down and no duplicate entry per condition.

| Environment or Actions variable | Default | Meaning |
|---|---:|---|
| START_HOUR | 16 | Local hour through the end of the target day |
| BUFFER_C | 2 | Extra margin from the bucket edge, 3.6°F at default |
| MAX_SPREAD_C | 2 | Maximum difference between the warmest and coldest remaining model extremes for strategy B |
| MIN_NO | 0 | Inclusive floor, subject to a strictly positive price |
| MAX_NO | 0.90 | Exclusive cap, so exactly 90¢ is skipped |
| PAPER_SHARES | 10 | Fixed whole shares per paper entry |

[Open-Meteo hourly temperatures](https://open-meteo.com/en/docs) are model estimates, including past hours. **Actual observations** come from routine [Aviation Weather Center METARs](https://aviationweather.gov/data/api/) for the airport specified in the market rules. A valid T remark takes precedence over the whole-degree group. Special reports are ignored. Local day boundaries account for daylight saving. A station with a gap over two hours, last observation over 90 minutes old, missing forecast or unrecognized rules is skipped. Hong Kong uses the [Observatory’s provisional daily extrema](https://data.gov.hk/en-data/dataset/hk-hko-rss-max-and-min-air-temp-since-midnight) with another 0.5°C margin because its final daily extract can differ. For a newly listed airport, the bot uses Aviation Weather Center station metadata and Open-Meteo’s automatic time zone lookup. It checks local midnight against the event start timestamp where available. An unsupported settlement source, incompatible rules or an unverified time zone blocks entry.

Four model families are requested explicitly via Open-Meteo at the reporting station coordinates. They are ECMWF IFS (ecmwf_ifs), NOAA GFS (gfs_seamless), DWD ICON (icon_seamless) and Météo-France (meteofrance_seamless, labeled MF). Grid values may differ from the airport. The latest routine observation is compared to each model interpolated to the report minute. The full observed error is carried forward **only** if it makes the outcome more reachable. Missing models or hourly gaps block entry.

**Two signal types.** The 2°C safety and spread thresholds are conservative starting choices, not measured guarantees.

* **A · Observed crossing.** Version 3 requires two routine observations at distinct station times on the market date. Each must clear the upper edge by the full buffer for a high or fall below the lower edge by the full buffer for a low. The latest correction for one observation time counts once. This can delay or miss a valid crossing. Both reports can still be corrected. Hong Kong’s provisional data cannot trigger A.
* **B · Forecast only.** For a high, the observed maximum, each model’s maximum so far and each adjusted remaining maximum must stay at least the buffer below the lower edge. For a low, the minima must all stay above the upper edge by the buffer. Raw remaining extremes must agree within MAX_SPREAD_C. The hourly window brackets local midnight. Forecasts share inputs and can all be wrong. Hong Kong has no current-reading adjustment because its feed reports daily extremes.

For a 25°C high bucket the edges are 24.5°C and 25.5°C. Two routine readings of at least 27.5°C qualify as crossed. To qualify from below, all tested maxima must be at most 22.5°C. Two-degree Fahrenheit bins and open-ended tails use the same edge rule. The card shows the relevant edge, the measured extreme, the remaining forecast extreme and the entry-time estimate of hours to resolution. Routine-report markets are estimated at local midnight through the next hour. Hong Kong shows a lower bound. The Gamma endDate can precede the end of the measurement day. Actual publication, challenges and settlement can take longer.

## V3 decision audit

The [daily CSV files](data/weather-decisions/) record one decision per orderable bucket evaluated in each successful scan during the local window. They also include unsupported events rejected during location validation. The [coverage report](data/coverage.md) summarizes the latest pass. Earlier scans are not reconstructed. Outside-window events, malformed listings, unavailable catalogues and failed scans remain coverage or log diagnostics.

Read `weather` separately from the final `decision`. A valid crossing or forecast can still lack a tradeable quote. `needs_second_report` means just one routine reading crossed the buffered edge. A 29°C report between 20°C and 18°C cannot alone eliminate a 21°C high. Forecast-only locks still require the observed extreme and all four models to clear the opposite side. Hong Kong remains forecast-only.

Prices are dollars per share and depths are shares at the best valid ask. Missing or invalid quotes stay blank. `second_ask` and `second_depth` record the confirmation check on eligible entries. Repeated observations of the same market are not independent bets. Use `market` to group them. The trial report separates v3 from earlier entries, which continue to settle under their original terms.

## Measuring prediction accuracy

The first available in-window forecast for every eligible METAR event is saved once in °C, independent of price, model agreement and trading. Each model’s raw remaining extreme is combined with the observed high or low at capture. Its prediction is checked against the final Polymarket bucket using that market’s units and rounding edges. All buckets must have settled with one unique YES winner. The report excludes unresolved, disputed or ambiguous outcomes from accuracy. These are daily bucket predictions, a different measure from NO paper win rate. Varying entry hours can make some events easier to predict. The trial does not adjust thresholds based on its own results.

### Forecast availability

The scanner saves validated hourly series from [Open-Meteo](https://open-meteo.com/) in `data/forecast-cache.json` between runners. A second scan within five minutes reuses them to reduce duplicate requests. Otherwise the scanner requests new forecasts. HTTP 429 stops further forecast requests for that scan. If a request fails, only a matching station, coordinates and local date with complete four-model coverage retrieved within 20 minutes may be used. Reuse never resets the timestamp. The time measures time since download, not the model publication date.

Every scan still requests new station observations and order books and recalculates the bias and remaining hours. A returned model with an invalid grid or incomplete series blocks that station. The log reports cache use, and any affected paper entry includes the original UTC retrieval time in the card and `cached_forecast_at` field. A complete outage without usable data still fails the job so it remains visible. A failed scan cannot be reconstructed from later prices.

## Ledger and delivery

`data/ledger.csv` has one row per alerted condition. It records entry and observation timestamps, the local cutoff, weather evidence, NO quote, depth, fee and eventual payout. The [taker fee](https://docs.polymarket.com/trading/fees) is shares × market rate × price × (1 − price), rounded to five decimals for the supported exponent of 1. Break-even = price + fee / shares. At 80¢ and a 1% rate that is 80.16%. On 10 shares a win earns $1.984 and a loss costs $8.016. Paper fills assume immediate access to displayed size. Latency and competition can make this optimistic.

Only a closed Gamma market with resolved status and final prices settles. A blank P&L is pending. Net P&L = shares × (NO payout − entry price) − fee. A 50/50 payout counts toward P&L but is excluded from binary win rate. The daily recap separates A and B with their win counts and net results. The recap uses the prior UTC day’s entries and newly recorded settlements. It also reports all-time settled net P&L, binary wins / decisions, unweighted mean entry across settled positions, worst single net loss, open count and latest scan coverage. Open positions contribute no unrealized P&L.

`queue` saves entries and a daily recap in the CSV and `data/summary.json`. The workflow commits before `deliver` contacts Telegram. The first run initializes the UTC date. Subsequent date changes enqueue one recap even on quiet days. Unsent cards retry with their original timestamp. An interruption between Telegram acceptance and saving receipts can repeat a message. The unique condition ID keeps the paper position single. The first Telegram-enabled scan also sends an opening week-to-date CSV. The first successful scan after Monday 00:00 UTC sends the previous Monday–Sunday CSV with one row per UTC day plus totals, including quiet days. The caption links to the full position ledger. Each document is queued with a fixed cutoff and retried until Telegram accepts it. There are no other routine notifications.

A qualifying setup counts once on the day the scanner records its simulated purchase. Wins, losses, split settlements and net profit count on the day the scanner records settlement, even for earlier entries. Win rate excludes splits and open positions. The open count and open cost refer to the period end. New cost includes entry fees, while realized net already subtracts fees. Dates before the trial are blank. Zero means no recorded activity and cannot prove that every scheduled scan ran. See the Actions logs to check for missing runs.
