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

130 of 160 station events graded. The first snapshot per event is frozen even when no trade qualifies. Each estimate combines the observed extreme with that model’s remaining forecast. Scores measure the exact winning bucket, independently of price.

| Model | High hits | Low hits | Combined |
|---|---:|---:|---:|
| ECMWF | 76/87 (87.4%) | 30/43 (69.8%) | 106/130 (81.5%) |
| GFS | 75/87 (86.2%) | 32/43 (74.4%) | 107/130 (82.3%) |
| ICON | 73/87 (83.9%) | 36/43 (83.7%) | 109/130 (83.8%) |
| MF | 81/87 (93.1%) | 31/43 (72.1%) | 112/130 (86.2%) |

Models share inputs. Several contracts can reflect one weather event. Small samples and correlated outcomes can make the observed win rate misleading.

[Paper ledger](ledger.csv) · [Forecast snapshots in °C](forecasts.csv) · [Method](../README.md)
