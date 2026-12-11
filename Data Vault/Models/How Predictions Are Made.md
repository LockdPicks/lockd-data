---
type: "model"
---
# How Predictions Are Made

## Games
1. **Ratings:** points-based ratings (with home field), opponent-adjusted [[EPA per Play]] for offense and defense, weighted toward recent games, plus late last season at low weight.
2. **Model margin:** ratings + EPA gap + rest difference, fit on 2006-2017.
3. **Final prediction:** 0.91 × closing line + 0.19 × model (fitted blend), because the line is better on its own ([[Game Model Backtest]]).
4. **Chances:** win, cover and over chances use the spread of past errors (about 12.8 pts for margin, 13.2 for totals).

## Props
1. **Recent average:** each stat weighted toward recent games (half-life 4 games, carries over from last season).
2. **Matchup:** times the opponent's [[Defense vs Position]] factor (weight fit per stat).
3. **Environment:** times the team's [[Implied Team Total]] versus its usual scoring.
4. **Floor line:** projection × the stat's 30th-percentile ratio from 2024 = the line cleared ~70% of the time ([[Floor Lines]]).
5. **Injuries:** players listed Out/Doubtful or not practicing are left off the safest lists ([[Injuries]]).

Data: [[Data Sources]].
