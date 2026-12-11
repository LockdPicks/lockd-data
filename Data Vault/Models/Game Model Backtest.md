---
type: "model"
---
# Game Model Backtest

Tested on 1871 games (2018-2025 (weeks 3+)), using only information available before each game. The model was fit on 2006-2017 and never saw the test years.

| Measure | This model | Closing line | Blend (model + line) |
|---|---|---|---|
| Average miss on margin (pts) | 10.33 | 9.93 | 9.96 |
| Picked the winner | 63.7% | 66.6% | |
| Average miss on total (pts) | 10.73 | 10.35 | |

## Betting the model's disagreements
Against the spread, when the model differed from the line by:

| Edge | Bets | Won |
|---|---|---|
| 1+ pts | 1372 | 50.3% |
| 2+ pts | 933 | 49.0% |
| 3+ pts | 633 | 50.7% |
| 4+ pts | 387 | 50.9% |
| 5+ pts | 220 | 53.6% |

Totals, when the model differed by:

| Edge | Bets | Won |
|---|---|---|
| 1+ pts | 1356 | 49.9% |
| 2+ pts | 885 | 48.8% |
| 3+ pts | 563 | 49.0% |
| 4+ pts | 305 | 47.2% |
| 5+ pts | 168 | 44.0% |

## By season (average margin miss)
| Season | Model | Market |
|---|---|---|
| 2018 | 10.27 | 10.03 |
| 2019 | 10.28 | 10.08 |
| 2020 | 10.39 | 10.18 |
| 2021 | 11.20 | 10.83 |
| 2022 | 8.94 | 8.66 |
| 2023 | 10.58 | 10.06 |
| 2024 | 10.19 | 9.55 |
| 2025 | 10.75 | 10.08 |

> [!important] Verdict
> The closing line is better than a stats-only game model every single season, and the model's disagreements win about 50%, below the 52.4% needed. Lockd should **not** post side or total picks from its own model. Game predictions in this vault start from the market and only lean slightly. See [[Market Efficiency]].
