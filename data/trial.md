# 90-day paper trial

Entries from 2026-12-29 22:20 UTC until 2027-03-29 22:20 UTC (exclusive). Open trades continue to settle.

Each condition is counted once under its first eligible signal. Net returns include modeled fees. Break-even is the mean cost per share across binary settlements. ROI uses settled entry costs.

| Group | Open | Settled | NO wins | Mean break-even | Net | ROI | Worst |
|---|---:|---:|---:|---:|---:|---:|---:|
| **All** | 0 | 0 | — | — | $+0.00 | — | $0.00 |
| All · Under 70¢ | 0 | 0 | — | — | $+0.00 | — | $0.00 |
| All · 70 to <75¢ | 0 | 0 | — | — | $+0.00 | — | $0.00 |
| All · 75 to 83¢ | 0 | 0 | — | — | $+0.00 | — | $0.00 |
| All · Over 83 to <90¢ | 0 | 0 | — | — | $+0.00 | — | $0.00 |
| **A · Observed crossing** | 0 | 0 | — | — | $+0.00 | — | $0.00 |
| **B · Four-model forecast** | 0 | 0 | — | — | $+0.00 | — | $0.00 |

## Forecast checks

61 of 88 station events graded. The first snapshot per event is frozen even when no trade qualifies. Each estimate combines the observed extreme with that model’s remaining forecast. Scores measure the exact winning bucket, independently of price.

| Model | High hits | Low hits | Combined |
|---|---:|---:|---:|
| ECMWF | 35/41 (85.4%) | 17/20 (85.0%) | 52/61 (85.2%) |
| GFS | 35/41 (85.4%) | 18/20 (90.0%) | 53/61 (86.9%) |
| ICON | 30/41 (73.2%) | 19/20 (95.0%) | 49/61 (80.3%) |
| MF | 36/41 (87.8%) | 16/20 (80.0%) | 52/61 (85.2%) |

Models share inputs. Several contracts can reflect one weather event. Small samples and correlated outcomes can make the observed win rate misleading.

[Paper ledger](ledger.csv) · [Forecast snapshots in °C](forecasts.csv) · [Method](../README.md)
