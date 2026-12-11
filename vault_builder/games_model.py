"""Team ratings, game model + backtest, market tendencies.
Usage: python3 games_model.py DATA_DIR OUT_DIR"""
import sys, json, glob, os
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import season_file, all_seasons, current_season

DATA, OUT = sys.argv[1], sys.argv[2]
os.makedirs(OUT, exist_ok=True)

g = pd.read_csv(f"{DATA}/games.csv", low_memory=False)
SEASON = current_season(g)
LAST = SEASON - 1
g = g[(g.season >= 2005)].copy()
g["is_reg"] = g.game_type == "REG"
g["primetime"] = g.gametime.fillna("13:00").str[:2].astype(int) >= 19

# team-week EPA from stats_team_week (history + current)
files = [season_file(DATA, "stats_team_week", s) for s in all_seasons(DATA, "stats_team_week") if s >= 2005]
tw = pd.concat([pd.read_csv(f, low_memory=False, usecols=lambda c: c in {
    "season", "week", "team", "season_type", "game_id", "opponent_team", "passing_epa", "rushing_epa",
    "attempts", "carries", "sacks_suffered", "passing_yards", "rushing_yards"}) for f in files])
tw = tw[(tw.season >= 2005)]
tw["plays"] = tw.attempts + tw.carries + tw.sacks_suffered
tw["epa_pp"] = (tw.passing_epa.fillna(0) + tw.rushing_epa.fillna(0)) / tw.plays
tw["pass_rate"] = (tw.attempts + tw.sacks_suffered) / tw.plays
tw = tw.drop_duplicates(["season", "week", "team"])
REMAP = {"OAK": "LV", "SD": "LAC", "STL": "LA", "LAR": "LA"}
for c in ["home_team", "away_team"]:
    g[c] = g[c].replace(REMAP)
for c in ["team", "opponent_team"]:
    tw[c] = tw[c].replace(REMAP)

teams = sorted(set(g.home_team) | set(g.away_team))
tix = {t: i for i, t in enumerate(teams)}
T = len(teams)


def solve(rows, ncoef, lam):
    """rows: list of (dict idx->coef, y, w). ridge on all but intercept (idx 0)."""
    X = np.zeros((len(rows), ncoef)); y = np.zeros(len(rows)); w = np.zeros(len(rows))
    for k, (cs, yy, ww) in enumerate(rows):
        for i, c in cs.items():
            X[k, i] += c
        y[k] = yy; w[k] = ww
    W = np.sqrt(w)[:, None]
    A = X * W; b = y * W[:, 0]
    R = np.eye(ncoef) * lam; R[0, 0] = 1e-6
    return np.linalg.solve(A.T @ A + R, A.T @ b)


def ratings_before(season, week, played, twk):
    """Ratings using games in `season` before `week` plus late games of previous season (down-weighted)."""
    cur = played[(played.season == season) & (played.week < week)]
    prev = played[(played.season == season - 1) & (played.week >= 10)]
    games = [(r, 1.0 * np.exp(-(week - r.week) / 10)) for r in cur.itertuples()]
    games += [(r, 0.25) for r in prev.itertuples()]
    # margin rating: idx0 = HFA, 1..T teams
    rows = []
    for r, w in games:
        hfa = 0 if r.location == "Neutral" else 1
        rows.append(({0: hfa, 1 + tix[r.home_team]: 1, 1 + tix[r.away_team]: -1}, r.home_score - r.away_score, w))
    mr = solve(rows, 1 + T, 4.0)
    # points: y = mu + hfa*home + off_team - def_opp   idx0 mu, 1 hfa, 2..T+1 off, T+2.. def
    rows = []
    for r, w in games:
        h = 0 if r.location == "Neutral" else 1
        rows.append(({0: 1, 1: h, 2 + tix[r.home_team]: 1, 2 + T + tix[r.away_team]: -1}, r.home_score, w))
        rows.append(({0: 1, 1: -h * 0, 2 + tix[r.away_team]: 1, 2 + T + tix[r.home_team]: -1}, r.away_score, w))
    pr = solve(rows, 2 + 2 * T, 6.0)
    # EPA/play: same structure
    gid_w = {r.game_id: w for r, w in games}
    sub = twk[twk.game_id.isin(gid_w)]
    rows = [({0: 1, 1 + tix[x.team]: 1, 1 + T + tix[x.opponent_team]: -1}, x.epa_pp, gid_w[x.game_id])
            for x in sub.itertuples() if x.team in tix and x.opponent_team in tix and np.isfinite(x.epa_pp)]
    er = solve(rows, 1 + 2 * T, 0.02) if rows else np.zeros(1 + 2 * T)
    return mr, pr, er


played = g.dropna(subset=["home_score"]).copy()
# fix relocated team codes across seasons
recs = []
for (season, week), wk in g.groupby(["season", "week"]):
    if season < 2006 or week < 2:
        continue
    mr, pr, er = ratings_before(season, week, played, tw)
    for r in wk.itertuples():
        h, a = tix[r.home_team], tix[r.away_team]
        hf = 0 if r.location == "Neutral" else 1
        recs.append(dict(game_id=r.game_id, season=season, week=week,
                         m_rating=mr[0] * hf + mr[1 + h] - mr[1 + a],
                         p_home=pr[0] + pr[1] * hf + pr[2 + h] - pr[2 + T + a],
                         p_away=pr[0] + pr[2 + a] - pr[2 + T + h],
                         epa_diff=(er[1 + h] - er[1 + T + h]) - (er[1 + a] - er[1 + T + a]),
                         rest_diff=(r.home_rest or 7) - (r.away_rest or 7)))
feat = pd.DataFrame(recs).merge(g, on=["game_id", "season", "week"])
feat["margin"] = feat.home_score - feat.away_score
feat["pts_total"] = feat.home_score + feat.away_score

# fit blend on 2006-2017, test 2018-2025
train = feat[(feat.season <= 2017) & feat.is_reg & feat.margin.notna() & (feat.week >= 3)]
test = feat[(feat.season.between(2018, LAST)) & feat.is_reg & feat.margin.notna() & (feat.week >= 3)].copy()
Xcols = ["m_rating", "epa_diff", "rest_diff"]
Xt = np.c_[np.ones(len(train)), train[Xcols].values]
beta = np.linalg.lstsq(Xt, train.margin.values, rcond=None)[0]
for d in (feat, test):
    d["model_margin"] = np.c_[np.ones(len(d)), d[Xcols].values] @ beta
    d["model_total"] = d.p_home + d.p_away
# blend with market
Xb = np.c_[np.ones(len(train)), train.spread_line.values, (np.c_[np.ones(len(train)), train[Xcols].values] @ beta)]
ok = np.isfinite(Xb).all(1)
bb = np.linalg.lstsq(Xb[ok], train.margin.values[ok], rcond=None)[0]
for d in (feat, test):
    d["blend_margin"] = bb[0] + bb[1] * d.spread_line + bb[2] * d.model_margin
tb = np.linalg.lstsq(np.c_[np.ones(ok.sum()), train.total_line.values[ok], (train.p_home + train.p_away).values[ok]],
                     train.pts_total.values[ok], rcond=None)[0]
for d in (feat, test):
    d["blend_total"] = tb[0] + tb[1] * d.total_line + tb[2] * d.model_total

t = test.dropna(subset=["spread_line", "total_line"])
bt = dict(
    games=int(len(t)), seasons=f"2018-{LAST} (weeks 3+)",
    mae_model=float((t.margin - t.model_margin).abs().mean()),
    mae_market=float((t.margin - t.spread_line).abs().mean()),
    mae_blend=float((t.margin - t.blend_margin).abs().mean()),
    su_model=float(((t.model_margin > 0) == (t.margin > 0))[t.margin != 0].mean()),
    su_market=float(((t.spread_line > 0) == (t.margin > 0))[(t.margin != 0) & (t.spread_line != 0)].mean()),
    total_mae_model=float((t.pts_total - t.model_total).abs().mean()),
    total_mae_market=float((t.pts_total - t.total_line).abs().mean()),
    blend_coefs=[float(x) for x in bb], model_coefs=dict(zip(["intercept"] + Xcols, map(float, beta))),
)
ats = []
for thr in [1, 2, 3, 4, 5]:
    d = t[(t.model_margin - t.spread_line).abs() >= thr]
    side_home = d.model_margin > d.spread_line
    cover = np.where(side_home, d.margin > d.spread_line, d.margin < d.spread_line)
    push = d.margin == d.spread_line
    ats.append(dict(edge=thr, n=int((~push).sum()), win=float(cover[~push.values].mean())))
bt["ats_by_edge"] = ats
tots = []
for thr in [1, 2, 3, 4, 5]:
    d = t[(t.model_total - t.total_line).abs() >= thr]
    over = d.model_total > d.total_line
    hit = np.where(over, d.pts_total > d.total_line, d.pts_total < d.total_line)
    push = d.pts_total == d.total_line
    tots.append(dict(edge=thr, n=int((~push).sum()), win=float(hit[~push.values].mean())))
bt["totals_by_edge"] = tots
# by season
bt["by_season"] = [dict(season=int(s), mae_model=float((d.margin - d.model_margin).abs().mean()),
                        mae_market=float((d.margin - d.spread_line).abs().mean()))
                   for s, d in t.groupby("season")]
json.dump(bt, open(f"{OUT}/backtest_games.json", "w"), indent=1)

# ---- current ratings (2026 before week 14) ----
pending = g[(g.season == SEASON) & g.home_score.isna()]
if not len(pending):
    json.dump(dict(next_week=None, season=SEASON), open(f"{OUT}/meta.json", "w"))
    print("No upcoming games: nothing to predict."); sys.exit(0)
NEXT = int(pending.week.min())
mr, pr, er = ratings_before(SEASON, NEXT, played, tw)
cur = tw[(tw.season == SEASON) & (tw.season_type == "REG")]
rat = []
for tm in sorted(set(g[(g.season == SEASON) & g.is_reg].home_team)):
    i = tix[tm]
    c = cur[cur.team == tm]
    gp = played[(played.season == SEASON) & played.is_reg & ((played.home_team == tm) | (played.away_team == tm))]
    pf = np.where(gp.home_team == tm, gp.home_score, gp.away_score)
    pa = np.where(gp.home_team == tm, gp.away_score, gp.home_score)
    opp = cur[cur.opponent_team == tm]
    rat.append(dict(team=tm, rating=float(mr[1 + i]), off_pts=float(pr[2 + i]), def_pts=float(pr[2 + T + i]),
                    off_epa=float(er[1 + i]), def_epa=float(er[1 + T + i]),
                    raw_off_epa=float((c.passing_epa.sum() + c.rushing_epa.sum()) / c.plays.sum()),
                    raw_def_epa=float((opp.passing_epa.sum() + opp.rushing_epa.sum()) / opp.plays.sum()),
                    pass_rate=float((c.attempts.sum() + c.sacks_suffered.sum()) / c.plays.sum()),
                    plays_pg=float(c.plays.mean()), pass_epa_pp=float(c.passing_epa.sum() / (c.attempts + c.sacks_suffered).sum()),
                    rush_epa_pp=float(c.rushing_epa.sum() / c.carries.sum()),
                    def_pass_epa=float(opp.passing_epa.sum() / (opp.attempts + opp.sacks_suffered).sum()),
                    def_rush_epa=float(opp.rushing_epa.sum() / opp.carries.sum()),
                    w=int((pf > pa).sum()), l=int((pf < pa).sum()), t=int((pf == pa).sum()),
                    pf_pg=float(pf.mean()), pa_pg=float(pa.mean()),
                    last3_margin=float((pf - pa)[-3:].mean())))
rat = pd.DataFrame(rat).sort_values("rating", ascending=False)
rat["rank"] = range(1, len(rat) + 1)
for c in ["off_epa", "def_epa", "pass_rate", "plays_pg", "def_pass_epa", "def_rush_epa"]:
    rat[c + "_rank"] = rat[c].rank(ascending=c in ("def_pass_epa", "def_rush_epa")).astype(int)
rat["pass_rate_rank"] = rat.pass_rate.rank(ascending=False).astype(int)
rat["plays_pg_rank"] = rat.plays_pg.rank(ascending=False).astype(int)
rat["off_epa_rank"] = rat.off_epa.rank(ascending=False).astype(int)
rat["def_epa_rank"] = rat.def_epa.rank(ascending=False).astype(int)
rat.to_csv(f"{OUT}/team_ratings.csv", index=False)

# ATS / OU records 2026 per team
s26 = feat[(feat.season == SEASON) & feat.margin.notna()]
rec = []
for tm in rat.team:
    d = s26[(s26.home_team == tm) | (s26.away_team == tm)]
    home = d.home_team == tm
    tm_margin = np.where(home, d.margin, -d.margin)
    tm_line = np.where(home, d.spread_line, -d.spread_line)
    cov = tm_margin - tm_line
    ou = d.pts_total - d.total_line
    rec.append(dict(team=tm, ats_w=int((cov > 0).sum()), ats_l=int((cov < 0).sum()), ats_p=int((cov == 0).sum()),
                    avg_cover=float(cov.mean()), over=int((ou > 0).sum()), under=int((ou < 0).sum()),
                    ou_push=int((ou == 0).sum()), avg_ou=float(ou.mean()),
                    fav_ats=f"{int(((cov>0)&(tm_line>0)).sum())}-{int(((cov<0)&(tm_line>0)).sum())}",
                    dog_ats=f"{int(((cov>0)&(tm_line<0)).sum())}-{int(((cov<0)&(tm_line<0)).sum())}"))
pd.DataFrame(rec).to_csv(f"{OUT}/team_ats.csv", index=False)

# ---- upcoming week predictions ----
up = feat[(feat.season == SEASON) & (feat.week == NEXT)].copy()
from math import erf, sqrt
SD = float((t.margin - t.blend_margin).std()); SDT = float((t.pts_total - t.blend_total).std())
ncdf = lambda x: 0.5 * (1 + erf(x / sqrt(2)))
up["home_win_prob"] = [ncdf(m / SD) for m in up.blend_margin]
up["home_cover_prob"] = [ncdf((m - l) / SD) for m, l in zip(up.blend_margin, up.spread_line)]
up["over_prob"] = [ncdf((m - l) / SDT) for m, l in zip(up.blend_total, up.total_line)]
up["proj_home"] = (up.blend_total + up.blend_margin) / 2
up["proj_away"] = (up.blend_total - up.blend_margin) / 2
up["implied_home"] = (up.total_line + up.spread_line) / 2
up["implied_away"] = (up.total_line - up.spread_line) / 2
keep = ["game_id", "week", "gameday", "gametime", "away_team", "home_team", "spread_line", "total_line", "roof", "temp",
        "wind", "div_game", "away_qb_name", "home_qb_name", "away_rest", "home_rest", "model_margin", "blend_margin",
        "model_total", "blend_total", "home_win_prob", "home_cover_prob", "over_prob", "proj_home", "proj_away",
        "implied_home", "implied_away", "home_moneyline", "away_moneyline", "stadium", "referee"]
up[keep].to_csv(f"{OUT}/upcoming_games.csv", index=False)
json.dump(dict(next_week=NEXT, season=SEASON, last=LAST, sd_margin=SD, sd_total=SDT, market_years=f"2015-{LAST}"), open(f"{OUT}/meta.json", "w"))

# ---- market tendencies 2015-2025 (+2026 separately) ----
m = feat[(feat.season.between(2015, LAST)) & feat.is_reg & feat.margin.notna() & feat.spread_line.notna()].copy()
m["home_cover"] = np.sign(m.margin - m.spread_line)
m["ou"] = np.sign(m.pts_total - m.total_line)
m["fav_home"] = m.spread_line > 0
m["fav_cover"] = np.where(m.fav_home, m.home_cover, -m.home_cover)


def rate(series):
    s = series[series != 0]
    return dict(n=int(len(s)), rate=float((s > 0).mean()) if len(s) else None)


tend = []
def add(name, cat, series, side):
    r = rate(series); r.update(name=name, cat=cat, side=side); tend.append(r)
add("Home teams ATS", "spread", m.home_cover, "home covers")
add("Favorites ATS", "spread", m.fav_cover, "favorite covers")
add("Big favorites (7+) ATS", "spread", m[m.spread_line.abs() >= 7].fav_cover, "favorite covers")
add("Huge favorites (10+) ATS", "spread", m[m.spread_line.abs() >= 10].fav_cover, "favorite covers")
add("Home underdogs ATS", "spread", m[m.spread_line < 0].home_cover, "home dog covers")
add("Divisional underdogs ATS", "spread", -m[m.div_game == 1].fav_cover, "dog covers")
add("Team off bye vs non-bye ATS", "spread", pd.concat([m[(m.home_rest >= 13) & (m.away_rest < 13)].home_cover,
                                                     -m[(m.away_rest >= 13) & (m.home_rest < 13)].home_cover]), "rested team covers")
add("Primetime underdogs ATS", "spread", -m[m.primetime].fav_cover, "dog covers")
add("All games over", "total", m.ou, "over")
add("Primetime games over", "total", m[m.primetime].ou, "over")
add("Divisional games over", "total", m[m.div_game == 1].ou, "over")
add("Dome/closed roof over", "total", m[m.roof.isin(["dome", "closed"])].ou, "over")
add("Outdoor wind 15+ mph over", "total", m[(m.wind >= 15)].ou, "over")
add("Outdoor temp 32F or less over", "total", m[(m.temp <= 32)].ou, "over")
add("High totals (48+) over", "total", m[m.total_line >= 48].ou, "over")
add("Low totals (39 or less) over", "total", m[m.total_line <= 39].ou, "over")
add("December+ games over", "total", m[m.week >= 14].ou, "over")
add("December+ home underdogs ATS", "spread", m[(m.week >= 14) & (m.spread_line < 0)].home_cover, "home dog covers")
add("Favorites after week 13 ATS", "spread", m[m.week >= 14].fav_cover, "favorite covers")
# key numbers
km = (m.margin.abs().value_counts(normalize=True).head(8))
json.dump(dict(tendencies=tend, key_margins={int(k): float(v) for k, v in km.items()},
               fav_su_by_spread=[dict(spread=f"{lo}-{hi}", n=int(len(d)), fav_win=float((np.sign(np.where(d.fav_home, d.margin, -d.margin)) > 0).mean()))
                                 for lo, hi in [(0, 2.5), (3, 3.5), (4, 6.5), (7, 9.5), (10, 30)]
                                 for d in [m[(m.spread_line.abs() >= lo) & (m.spread_line.abs() <= hi)]]]),
          open(f"{OUT}/market_tendencies.json", "w"), indent=1)
# 2026 season so far market
s = s26.dropna(subset=["spread_line"])
json.dump(dict(games=int(len(s)), home_cover=rate(np.sign(s.margin - s.spread_line)),
               over=rate(np.sign(s.pts_total - s.total_line)),
               fav_cover=rate(np.where(s.spread_line > 0, np.sign(s.margin - s.spread_line), -np.sign(s.margin - s.spread_line))),
               avg_total=float(s.pts_total.mean()), avg_line=float(s.total_line.mean())),
          open(f"{OUT}/market_current.json", "w"), indent=1)
print(json.dumps(bt, indent=1)[:2500])
print(rat.head(10).to_string())
