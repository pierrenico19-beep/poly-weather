# LittleBitBadBoy · public trade audit

Snapshot 2026-12-29T21:45:39.843756+00:00. First fill 2026-03-01T11:51:13+00:00. [Profile](https://polymarket.com/@LittleBitBadBoy) matched by exact username, public identifier `0x0335cb69dd7498a24c39edea33c925ce51d36eca`.

## What the claim gets right

The reference describes roughly 2,534 markets and $12.3k profit from March 2026.
The [profile stats](https://data-api.polymarket.com/v2/user-stats?user=0x0335cb69dd7498a24c39edea33c925ce51d36eca) show 2,538 markets, $12,347.21 gross trade P&L,
$-562.40 signed net fees and $11,784.81 position P&L including $-69.09 unrealized.
Economic P&L including other income is $11,790.79. The headline resembles gross profit. Interpreting it as net profit from late NO trades overstates the evidence.

| First buy cohort | Markets | Any sell | Mean first | Buy VWAP | Final P&L count | Profitable | Net sum | Per final | Worst | Held wins / binary outcomes |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| All | 2540 | 1925 | 96.08¢ | 95.65¢ | 2532 | 97.39% | $11,716.12 | $4.63 | $-1,000.45 | 2498/2536 (98.50%) |
| Daily temperature | 2534 | 1924 | 96.23¢ | 95.82¢ | 2526 | 97.55% | $11,718.86 | $4.64 | $-1,000.45 | 2496/2530 (98.66%) |
| NO first | 2360 | 1799 | 97.52¢ | 96.29¢ | 2353 | 98.22% | $11,929.20 | $5.07 | $-1,000.45 | 2342/2357 (99.36%) |
| NO 75–83¢ | 26 | 11 | 79.46¢ | 82.98¢ | 25 | 96.00% | $725.82 | $29.03 | $-404.62 | 24/25 (96.00%) |
| V2 · Late NO below 90¢ | 19 | 10 | 74.43¢ | 76.90¢ | 19 | 94.74% | $869.40 | $45.76 | $-404.62 | 18/19 (94.74%) |
| Band on event day from 16h | 6 | 1 | 77.47¢ | 81.92¢ | 6 | 83.33% | $-211.63 | $-35.27 | $-404.62 | 5/6 (83.33%) |

The biggest finalized weather loss was $-1,000.45 on “Will the highest temperature in Seoul be 16°C on March 29?”.
Only 26 of 2,534 weather markets (1.03%) began with a NO at 75–83¢.
Only 6 also began at or after 16:00 on the event date. Their actual combined result was $-211.63. Position sizes differ and early sales matter.
Buying exactly 10 shares at each first price and holding the 6 late binary outcomes would have returned $+3.52 in total before fees and slippage. The historical fills do not prove 10 shares were available at those prices.

The pattern explains very little of the account’s activity. We cannot verify historical locks without contemporaneous weather forecasts and books.

## Extension for the under-90¢ trial

Same first-buy rule, same local event day, 16:00 onward. This illustration assumes a flat ten shares held to resolution at each first price, with the current 1% weather fee coefficient applied to every entry. Actual fees and displayed size at the time may differ. The table above reports the account’s actual results separately.

| NO ask proxy | First entries | Held wins / settled | Simulated net |
|---|---:|---:|---:|
| Under 70¢ | 4 | 4/4 | $+21.57 |
| 70 to <75¢ | 1 | 1/1 | $+2.66 |
| 75 to 83¢ | 6 | 5/6 | $+3.41 |
| Over 83 to <90¢ | 8 | 8/8 | $+10.64 |
| Overall | 19 | 18/19 | $+38.29 |

These entries were selected by a trader. They cannot tell us how often a four-model signal would have been right. Results by price are exploratory and depend on very few outcomes. See the [prospective paper trial](../data/trial.md) for actual scanner results.

## Counting rules

* [Data API v2](https://docs.polymarket.com/migrate/data-api-v1-to-v2) activity with type TRADE, positions with status CLOSED plus the default open and redeemable list, all cursor pages. 9,552 trade records across 2,540 condition IDs. A condition means one binary bucket. The stats snapshot reports 9,490 fills. Endpoint totals can differ due to indexing, scope or timing. No rows were invented to reconcile them.
* Group by condition, classify by earliest BUY, retaining feed order for tied timestamps. Daily slugs include archived prefixes. Mean first is equal-weighted across markets. Buy VWAP weights every buy in that cohort by shares, including adds or opposite sides. Any sell counts markets with at least one sale.
* Sum total_pnl across both sides per condition, including unredeemed final losses. Exclude open positions and 5 conditions missing from position data. Profitable means strictly positive net P&L. The denominator for mean profit and hit rate is finalized conditions. Different cohorts overlap.
* Held wins use the first purchased side and independently query closed [Gamma markets](https://gamma-api.polymarket.com/markets/keyset) with resolved status and binary payout. Missing or nonbinary results stay out. This measures direction, irrespective of exit price. It does not measure the scanner’s future accuracy.

## First entry by local clock hour

IANA station-city time including daylight saving. Unknown zone counts are 0 overall and 0 in band.

| Hour | All weather | NO 75–83¢ | Band on target date |
|---:|---:|---:|---:|
| 00 | 222 | 2 | 2 |
| 01 | 47 | 0 | 0 |
| 02 | 64 | 0 | 0 |
| 03 | 72 | 0 | 0 |
| 04 | 99 | 1 | 1 |
| 05 | 91 | 0 | 0 |
| 06 | 71 | 1 | 1 |
| 07 | 37 | 0 | 0 |
| 08 | 29 | 0 | 0 |
| 09 | 55 | 1 | 1 |
| 10 | 104 | 0 | 0 |
| 11 | 207 | 1 | 1 |
| 12 | 247 | 4 | 4 |
| 13 | 282 | 4 | 4 |
| 14 | 266 | 4 | 4 |
| 15 | 227 | 2 | 2 |
| 16 | 172 | 3 | 3 |
| 17 | 100 | 2 | 2 |
| 18 | 32 | 0 | 0 |
| 19 | 10 | 0 | 0 |
| 20 | 12 | 0 | 0 |
| 21 | 29 | 1 | 1 |
| 22 | 22 | 0 | 0 |
| 23 | 37 | 0 | 0 |

## Initial defaults and risk

The original 75–83¢ hypothesis is tracked separately within the expanded range. Start at 16:00 local, the most frequent qualifying hour in the late window in the initial audit. Most band activity occurred earlier. Fix size at 10 shares to isolate accuracy from sizing. The 2°C buffer is a conservative test parameter, uncalibrated by this history.
At 80¢ one $0.80 loss wipes out four $0.20 wins before fees. Fees push the required win rate above 80%. Six late entries cannot establish an edge. Correlated buckets can lose together across a bad forecast.

Run `python3 research.py` to refresh this document. Use `--save /tmp/audit.json` to retain the source snapshot outside Git and `--load /tmp/audit.json` to replay it. Live totals will change.
