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

24 of 85 station events graded. The first snapshot per event is frozen even when no trade qualifies. Each estimate combines the observed extreme with that model’s remaining forecast. Scores measure the exact winning bucket, independently of price.

| Model | High hits | Low hits | Combined |
|---|---:|---:|---:|
| ECMWF | 13/14 (92.9%) | 9/10 (90.0%) | 22/24 (91.7%) |
| GFS | 13/14 (92.9%) | 8/10 (80.0%) | 21/24 (87.5%) |
| ICON | 10/14 (71.4%) | 9/10 (90.0%) | 19/24 (79.2%) |
| MF | 13/14 (92.9%) | 7/10 (70.0%) | 20/24 (83.3%) |

Models share inputs. Several contracts can reflect one weather event. Small samples and correlated outcomes can make the observed win rate misleading.

[Paper ledger](ledger.csv) · [Forecast snapshots in °C](forecasts.csv) · [Method](../README.md)
