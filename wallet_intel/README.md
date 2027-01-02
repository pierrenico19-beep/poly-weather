# Can a public trade still be followed at a profit?

[Scorecard](../data/wallet/results.md) · [Ledger](../data/wallet/ledger.csv) · [Runs](https://github.com/pierrenico19-beep/poly-weather/actions/workflows/wallet.yml)

This separate 90-day forward study checks public taker trades across categories. It places no orders, has no exchange credentials and never connects to a wallet. A new address does not identify a new person. Several addresses can have one owner. Buying can reflect hedging, a public headline, luck or manipulation. No alert establishes access to confidential information. Follow [Polymarket’s integrity rules](https://integrity.polymarket.com/).

## Entry rules

Read [Data API v2](https://docs.polymarket.com/migrate/data-api-v1-to-v2) trades from the last 30 minutes. Use fills worth at least $100 each. The first hosted scan used $500 and generated no signals. The floor was reduced before any entries to capture more split purchases. Group buys by account and event. Ignore groups showing a sale or multiple outcomes among these fills. At least one qualifying recent buy must be within 10 minutes. The amount and reference price are observed dollars and share-weighted price across qualifying accounts.

| Signal | Requirements |
| --- | --- |
| Fresh concentration | Account under 72 hours old, at most five markets, over 80% of all recorded buy dollars in one event, only one outcome bought there and no sales there. Observed price below 30¢ and at least $1,000 bought. |
| Fresh cluster | Five or more distinct fresh accounts meeting those concentration and price rules on the same token. Each needs at least $100, with $1,000 combined. |
| Established | At least $1,000 bought per account. Account age at least 90 days, at least $20,000 in both realized market P&L and total position P&L, plus the history screen below. |
| Established consensus | At least three qualifying established accounts on one token. |

## Corrected history and alert rules (v2)

Use the most recent **500 positions combined** from the time-sorted CLOSED and REDEEMABLE feeds. This includes unredeemed losses at zero, unclaimed wins and splits. Combine by condition and token before taking the sample. Skip inconsistent or incomplete histories. Exclude the target event and rows whose last activity is at or after the reference fill. The API reports current status. Last activity can precede settlement, so later replays cannot reconstruct the exact state at entry.

- **Overall** — require 100 distinct historical markets, three profitable UTC calendar months, estimated ROI of at least 10% and a positive total after removing the largest winning event. Reject histories with multiple positions in at least 10% of markets as a rough hedge filter.
- **Category** — separately require 10 distinct events in the same category, at least 10% estimated ROI and positive P&L after removing the best event. Several outcomes in a single event count only once towards the event minimum. Every established wallet in a consensus must pass individually.
- **Calculation** — divide the sum of reported total P&L by the sum of average entry price times total shares. The sample can include early sales. Open exposures, external hedges and transfers may distort ROI. This screen estimates the original account's record. Only the forward paper ledger measures results at the scanner's prices.

### What goes to Telegram

Polymarket event tags determine each category. Geopolitics, politics (including elections), corporate events and awards get first access to the 200-account scan budget and first place in the delivery queue. Other recognized non-sports categories can qualify under the same history rules. Sports and esports tags take priority over all topical tags. Fixture names, slugs and market metadata supply additional sports checks. A missing historical classification prevents an established wallet from qualifying.

Sports, esports and fresh-wallet signals are paper comparisons only. New accounts lack enough category history to qualify for alerts. The GitHub CSV and scorecard retain all prior records as `legacy` and keep the corrected `v2` and expanded `v3` cohorts separate. The `silent` notice means a simulated entry without a Telegram card or delivery follow-up. Only eligible v2 and v3 rows appear in the wallet Telegram recap and CSV. Legacy and silent positions still settle on GitHub. The weather scanner has a separate notification policy.

## V3 coverage and risk limits

The scanner skips completed 5- and 15-minute crypto rounds with timestamped slugs and events with an existing first decision before profile lookup. It skips the entire entry pass if a 30-minute trade window is truncated, since unseen sales could change the signal. The 200-account limit is a ceiling. Discovery has 105 seconds to start public reads, with up to 16 profile workers sharing request pacing for stats, positions, activity and event tags. A rate limit stops new discovery reads. Previously validated candidates must still pass fresh quote checks. Monitor the V3 sampling section and Actions logs for truncation, account caps, profiles left unchecked or API failures.

The [topic list](exposure.py) uses keywords in the question and event slug for Politics and Geopolitics. It is a proxy for shared risk and may miss connections or group unrelated events together. Every open position including prior versions counts toward a maximum of two per recognized topic. An event can consume multiple limits. Opposite directions do not cancel each other. Unmatched markets keep the existing event-level guard. A blocked entry becomes `pass_exposure`, has no shares, fee or notification, and is not revisited. The first decision for other events remains independent. Settlement releases capacity. No historical entry is removed or resized.

The [scorecard](../data/wallet/results.md) reports entry costs by topic, alert-only vs comparison results, and the later quote test for each updated version. Overlapping topic costs must not be summed. Use the delayed results to evaluate whether a signal was still available after delivery. Fees and finite depth can erase an apparent advantage. Do not infer profitability from the original trader’s history.

## Execution and reporting

- Freeze the first decision per event, including skips. Prefer priority categories and alert-eligible entries. In a tie choose the most accounts, then largest dollar amount, then token ID. Clusters take precedence within a group. Later agreement cannot retroactively upgrade a signal.
- Wait 20 seconds after screening, then fetch Gamma metadata and a CLOB book. Require trading enabled, two token IDs, an uncrossed ask, a quote at most 60 seconds old and timestamped at least 20 seconds after the latest qualifying trade. Skip signals older than ten minutes.
- Simulate up to $10 before fees, rounded down to 0.01 share. Require enough displayed shares at the best ask, minimum order size, price below 90¢ and a rise of at most both 2.5¢ and 15% relative to the observed average. For example, a source price of 10¢ permits at most 11.5¢. Apply the market fee rate × shares × price × (1 − price), or zero for fee-free markets. Skip unknown schedules.
- The quote precedes Telegram delivery. A human may get a different price or no fill. The ledger records source time in Unix seconds, check time in UTC, delay, ask, depth and delivery receipt. Old notices expire after five minutes. Use the receipt to measure extra delay. A network failure after acceptance can cause a duplicate message.
- A separate timing check tests the first scan 1–15 minutes after Telegram acceptance. It reapplies the price and liquidity limits using a new book. A late scan counts as missed. The after-Telegram result tracks only fillable follow-ups with confirmed settlements. It is never added to primary P&L.
- Hold to confirmed Gamma resolution by token ID, including split payouts. Net P&L equals shares × (payout − entry) − entry fee. ROI divides settled profit by settled cost including fees. Profitable percentage counts positive net results. Open risk is excluded. Compare results without the best event and across the four groups. One large win can hide repeated losses. Positive results require independent replication and testing for further slippage. A quiet 90 days may be inconclusive.
- The existing Telegram chat receives a startup CSV, paper entry cards, cumulative weekly CSVs and a closing update. New entries stop after 90 days. Outstanding positions continue to settle. The ledger omits public addresses and transaction hashes. Public event details may still allow matching trades.

cron-job.org requests a GitHub Actions run every five minutes. The native GitHub schedule remains a fallback. Starts may be delayed or dropped. This is sampled coverage. At most twelve 500-fill pages and 200 candidate accounts (priority categories first, then other alertable topics, then recent activity within each group) are checked per pass. Smaller fills, split orders, unavailable profiles, old books and gaps between runs can hide activity. Run logs report overlapping samples and coverage limits. Never sum those samples as distinct trades. The state file keeps the first sample each UTC day. Set repository variable `WALLET_STUDY_ENABLED=false` to pause this workflow alone. The hosted job requires a public repository and uses the same two Telegram secrets as weather.

Run locally from the repository root with Python 3.11+ and no secrets.

```bash
python3 -m unittest -q wallet_intel.test_study
python3 -m wallet_intel.run paper
```

Local results stay in `local-data/wallet/`. Repeating the command continues that local study.
