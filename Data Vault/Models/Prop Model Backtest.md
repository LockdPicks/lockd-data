---
type: "model"
---
# Prop Model Backtest

Settings were fit on 2024 and tested on 2025, using only games before each one.

| Pos | Stat | Test games | Avg miss (model) | Avg miss (recent average only) | Cleared 70% floor | Cleared 60% line |
|---|---|---|---|---|---|---|
| QB | Pass yds | 548 | 67.19 | 67.19 | 68% | 57% |
| QB | Completions | 548 | 5.40 | 5.46 | 68% | 59% |
| QB | Pass attempts | 548 | 7.95 | 8.04 | 68% | 58% |
| QB | Pass TDs | 548 | 0.98 | 0.99 | 68% | 56% |
| QB | Rush yds | 548 | 11.56 | 11.37 | 71% | 58% |
| RB | Rush yds | 771 | 26.58 | 26.78 | 72% | 62% |
| RB | Carries | 771 | 4.31 | 4.24 | 73% | 61% |
| RB | Receptions | 771 | 1.32 | 1.32 | 68% | 61% |
| RB | Rec yds | 771 | 13.17 | 13.29 | 67% | 57% |
| RB | Rush+rec yds | 771 | 30.62 | 30.95 | 70% | 60% |
| WR | Rec yds | 1149 | 27.92 | 27.92 | 69% | 56% |
| WR | Receptions | 1149 | 1.77 | 1.77 | 66% | 55% |
| WR | Targets | 1149 | 2.42 | 2.42 | 67% | 56% |
| TE | Rec yds | 462 | 21.88 | 22.14 | 71% | 61% |
| TE | Receptions | 462 | 1.76 | 1.76 | 71% | 61% |
| TE | Targets | 462 | 2.11 | 2.11 | 72% | 61% |

**What it shows**
- The **70% floor lines hold up**: players cleared them 66%-73% of the time in a season the model never saw. That's the number to compare with sportsbook alt lines. See [[Floor Lines]].
- Matchup and game-environment adjustments help only a little over a player's own recent average. Usage drives props; matchups fine-tune them.
- The 60% line came in a bit under 60% for receivers, so it's shown for reference only.

## Anytime TD calibration (2025, before adjustment)
| Raw TD chance | Players | Predicted | Actually scored |
|---|---|---|---|
| (0.0, 0.2] | 627 | 12% | 22% |
| (0.2, 0.3] | 558 | 25% | 30% |
| (0.3, 0.4] | 513 | 35% | 30% |
| (0.4, 0.5] | 364 | 45% | 39% |
| (0.5, 0.6] | 194 | 54% | 46% |
| (0.6, 1.0] | 111 | 67% | 48% |

Raw TD chances were too high at the top and too low at the bottom, so every TD chance in this vault is adjusted with a fitted line (about 0.16 + 0.51 × raw). See [[TD Variance]].
