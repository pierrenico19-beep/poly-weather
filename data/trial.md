# 90-day paper trial

Entries from 2026-12-29 22:20 UTC until 2027-03-29 22:20 UTC (exclusive). Open trades continue to settle.

Each condition is counted once under its first eligible signal. Net returns include modeled fees. Break-even is the mean cost per share across binary settlements. ROI uses settled entry costs.

| Group | Open | Settled | NO wins | Mean break-even | Net | ROI | Worst |
|---|---:|---:|---:|---:|---:|---:|---:|
| **All** | 1 | 0 | — | — | $+0.00 | — | $0.00 |
| All · Under 70¢ | 1 | 0 | — | — | $+0.00 | — | $0.00 |
| All · 70 to <75¢ | 0 | 0 | — | — | $+0.00 | — | $0.00 |
| All · 75 to 83¢ | 0 | 0 | — | — | $+0.00 | — | $0.00 |
| All · Over 83 to <90¢ | 0 | 0 | — | — | $+0.00 | — | $0.00 |
| **A · Observed crossing** | 1 | 0 | — | — | $+0.00 | — | $0.00 |
| A · Under 70¢ | 1 | 0 | — | — | $+0.00 | — | $0.00 |
| **B · Four-model forecast** | 0 | 0 | — | — | $+0.00 | — | $0.00 |
| V3 · two-report rule | 0 | 0 | — | — | $+0.00 | — | $0.00 |
| Earlier rules | 1 | 0 | — | — | $+0.00 | — | $0.00 |

## Forecast checks

271 of 298 station events graded. The first snapshot per event is frozen even when no trade qualifies. Each estimate combines the observed extreme with that model’s remaining forecast. Scores measure the exact winning bucket, independently of price.

| Model | High hits | Low hits | Combined |
|---|---:|---:|---:|
| ECMWF | 164/182 (90.1%) | 58/89 (65.2%) | 222/271 (81.9%) |
| GFS | 161/182 (88.5%) | 66/89 (74.2%) | 227/271 (83.8%) |
| ICON | 162/182 (89.0%) | 68/89 (76.4%) | 230/271 (84.9%) |
| MF | 164/182 (90.1%) | 63/89 (70.8%) | 227/271 (83.8%) |

Models share inputs. Several contracts can reflect one weather event. Small samples and correlated outcomes can make the observed win rate misleading.

[Paper ledger](ledger.csv) · [Forecast snapshots in °C](forecasts.csv) · [Method](../README.md)
