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

## Forecast checks

254 of 295 station events graded. The first snapshot per event is frozen even when no trade qualifies. Each estimate combines the observed extreme with that model’s remaining forecast. Scores measure the exact winning bucket, independently of price.

| Model | High hits | Low hits | Combined |
|---|---:|---:|---:|
| ECMWF | 154/169 (91.1%) | 55/85 (64.7%) | 209/254 (82.3%) |
| GFS | 149/169 (88.2%) | 62/85 (72.9%) | 211/254 (83.1%) |
| ICON | 149/169 (88.2%) | 66/85 (77.6%) | 215/254 (84.6%) |
| MF | 155/169 (91.7%) | 59/85 (69.4%) | 214/254 (84.3%) |

Models share inputs. Several contracts can reflect one weather event. Small samples and correlated outcomes can make the observed win rate misleading.

[Paper ledger](ledger.csv) · [Forecast snapshots in °C](forecasts.csv) · [Method](../README.md)
