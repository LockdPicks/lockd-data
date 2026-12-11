"""Player usage trends, defense vs position, prop projections + backtest, same-game correlations.
Usage: python3 players.py DATA_DIR OUT_DIR"""
import sys, json, os
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import read_season

DATA, OUT = sys.argv[1], sys.argv[2]
REMAP = {"OAK": "LV", "SD": "LAC", "STL": "LA", "LAR": "LA"}
meta = json.load(open(f"{OUT}/meta.json")); NEXT = meta["next_week"]
S = meta["season"]; LAST = S - 1; TRAIN = S - 2

cols = ["player_id", "player_display_name", "position", "season", "week", "season_type", "game_id", "team", "opponent_team",
        "completions", "attempts", "passing_yards", "passing_tds", "passing_interceptions", "carries", "rushing_yards",
        "rushing_tds", "receptions", "targets", "receiving_yards", "receiving_tds", "target_share", "air_yards_share",
        "receiving_air_yards", "wopr", "fantasy_points_ppr", "passing_epa", "rushing_epa", "receiving_epa"]
frames = []
for s in range(S - 4, S + 1):
    f = read_season(DATA, "stats_player_week", s, usecols=lambda c: c in cols)
    if f is not None:
        frames.append(f)
pw = pd.concat(frames)
pw = pw.copy()
pw["team"] = pw.team.replace(REMAP); pw["opponent_team"] = pw.opponent_team.replace(REMAP)
pw = pw[pw.position.isin(["QB", "RB", "WR", "TE"])]
num = [c for c in cols if c not in ("player_id", "player_display_name", "position", "season", "week", "season_type", "game_id", "team", "opponent_team")]
pw[num] = pw[num].fillna(0)
pw["tds"] = pw.rushing_tds + pw.receiving_tds
pw["rush_rec_yds"] = pw.rushing_yards + pw.receiving_yards

g = pd.read_csv(f"{DATA}/games.csv", low_memory=False)
g = g[g.season >= S - 4]
for c in ["home_team", "away_team"]:
    g[c] = g[c].replace(REMAP)
# team-game frame with implied totals and points
tg = pd.concat([
    pd.DataFrame(dict(game_id=g.game_id, season=g.season, week=g.week, team=g.home_team, opp=g.away_team,
                      pts=g.home_score, implied=(g.total_line + g.spread_line) / 2, roof=g.roof, home=1)),
    pd.DataFrame(dict(game_id=g.game_id, season=g.season, week=g.week, team=g.away_team, opp=g.home_team,
                      pts=g.away_score, implied=(g.total_line - g.spread_line) / 2, roof=g.roof, home=0))])
tg = tg.sort_values(["team", "season", "week"])
tg["pts_prior"] = tg.groupby(["team", "season"]).pts.transform(lambda s: s.shift().expanding().mean())
tg["n_prior"] = tg.groupby(["team", "season"]).pts.transform(lambda s: s.shift().expanding().count())
tg["pts_prior"] = (tg.pts_prior.fillna(22.5) * tg.n_prior.fillna(0) + 22.5 * 4) / (tg.n_prior.fillna(0) + 4)
tg["env"] = (tg.implied / tg.pts_prior).clip(0.6, 1.6)

# team shares (carry share)
team_car = pw.groupby(["game_id", "team"]).carries.sum().rename("team_carries")
pw = pw.join(team_car, on=["game_id", "team"])
pw["carry_share"] = np.where(pw.team_carries > 0, pw.carries / pw.team_carries, 0)

# snaps
sn = []
for s in range(S - 4, S + 1):
    f = read_season(DATA, "snap_counts", s)
    if f is not None:
        sn.append(f)
sn = pd.concat(sn)
sn["team"] = sn.team.replace(REMAP)
sn = sn[["season", "week", "team", "player", "offense_pct"]].drop_duplicates(["season", "week", "team", "player"])
pw = pw.merge(sn, left_on=["season", "week", "team", "player_display_name"], right_on=["season", "week", "team", "player"], how="left")

STATS = {"QB": ["passing_yards", "completions", "attempts", "passing_tds", "rushing_yards"],
         "RB": ["rushing_yards", "carries", "receptions", "receiving_yards", "rush_rec_yds", "tds"],
         "WR": ["receiving_yards", "receptions", "targets", "tds"],
         "TE": ["receiving_yards", "receptions", "targets", "tds"]}
ALL = sorted({s for v in STATS.values() for s in v})

# ---- defense vs position (allowed per game by position) ----
pos_allowed = pw.groupby(["season", "week", "game_id", "opponent_team", "position"])[ALL + ["fantasy_points_ppr"]].sum().reset_index()
# QB: only the top-attempt QB is meaningful; sums fine.
pos_allowed = pos_allowed.sort_values(["opponent_team", "position", "season", "week"])
lg = pos_allowed.groupby(["season", "position"])[ALL + ["fantasy_points_ppr"]].transform("mean")
grp = pos_allowed.groupby(["opponent_team", "position", "season"])
for s in ALL + ["fantasy_points_ppr"]:
    prior = grp[s].transform(lambda x: x.shift().expanding().mean())
    n = grp[s].transform(lambda x: x.shift().expanding().count()).fillna(0)
    f = (prior / lg[s]).fillna(1.0)
    pos_allowed[f"dfac_{s}"] = 1 + (f - 1) * n / (n + 6)

# ---- projections (vectorized, prior-games only) ----
pw = pw.sort_values(["player_id", "season", "week"]).reset_index(drop=True)
gp = pw.groupby("player_id")
for s in ALL + ["target_share", "carry_share", "offense_pct", "air_yards_share"]:
    pw[f"ew_{s}"] = gp[s].transform(lambda x: x.shift().ewm(halflife=4, min_periods=1).mean())
pw["games_prior"] = gp.cumcount()
pw = pw.merge(pos_allowed[["season", "week", "opponent_team", "position"] + [f"dfac_{s}" for s in ALL]],
              on=["season", "week", "opponent_team", "position"], how="left")
pw = pw.merge(tg[["season", "week", "team", "env", "implied"]], on=["season", "week", "team"], how="left")


def project(df, s, a, b):
    return df[f"ew_{s}"] * df[f"dfac_{s}"].fillna(1) ** a * df.env.fillna(1) ** b


def eligible(df, pos):
    d = df[(df.position == pos) & (df.games_prior >= 4)]
    if pos == "QB":
        d = d[d.ew_attempts >= 20]
    elif pos == "RB":
        d = d[(d.ew_carries + d.ew_receptions) >= 8]
    else:
        d = d[d.ew_targets >= 4]
    return d


fit = {}
bt_rows = []
for pos, stats in STATS.items():
    for s in stats:
        tr = eligible(pw[pw.season == TRAIN], pos); te = eligible(pw[pw.season == LAST], pos)
        best = None
        for a in [0, 0.5, 1.0]:
            for b in [0, 0.5, 1.0]:
                mae = (tr[s] - project(tr, s, a, b)).abs().mean()
                if best is None or mae < best[0]:
                    best = (mae, a, b)
        _, a, b = best
        ptr = project(tr, s, a, b)
        r = (tr[s] / ptr.replace(0, np.nan)).dropna()
        q = {k: float(r.quantile(k)) for k in [0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8]}
        pte = project(te, s, a, b)
        naive = te[f"ew_{s}"]
        # season-average naive (no recency) for comparison
        clear70 = float((te[s] >= q[0.3] * pte).mean())
        clear60 = float((te[s] >= q[0.4] * pte).mean())
        over_med = float((te[s] > q[0.5] * pte).mean())
        fit[f"{pos}:{s}"] = dict(a=a, b=b, q=q)
        bt_rows.append(dict(pos=pos, stat=s, n_test=int(len(te)), def_weight=a, env_weight=b,
                            mae_model=float((te[s] - pte).abs().mean()), mae_recent_avg=float((te[s] - naive).abs().mean()),
                            floor70_line_mult=q[0.3], floor70_hit_2025=clear70, floor60_hit_2025=clear60,
                            median_over_2025=over_med))
pd.DataFrame(bt_rows).to_csv(f"{OUT}/prop_backtest.csv", index=False)

# TD calibration: P(anytime TD) = 1-exp(-lambda)
td = pd.concat([eligible(pw[pw.season == LAST], p) for p in ["RB", "WR", "TE"]])
lam = project(td, "tds", fit[f"{td.position.iloc[0]}:tds"]["a"], 0.5)
td = td.assign(p_td=1 - np.exp(-lam.clip(0, 3)), hit=(td.tds > 0))
td_cal = td.groupby(pd.cut(td.p_td, [0, .2, .3, .4, .5, .6, 1])).agg(n=("hit", "size"), pred=("p_td", "mean"), actual=("hit", "mean")).reset_index()
td_cal["p_td"] = td_cal.p_td.astype(str)
td_cal.to_csv(f"{OUT}/td_calibration.csv", index=False)
TDC = np.polyfit(td.p_td, td.hit.astype(float), 1)
json.dump(dict(slope=float(TDC[0]), intercept=float(TDC[1])), open(f"{OUT}/td_cal_coefs.json", "w"))

# ---- build "next week" rows from latest player state ----
cur = pw[pw.season == S]
last = cur.sort_values(["season", "week"]).groupby("player_id").tail(1).copy()
latest_team_week = cur.groupby("team").week.max()
# compute EW including latest game (not shifted) for the forecast
full = pw[pw.season >= LAST].sort_values(["player_id", "season", "week"])
ew_now = full.groupby("player_id")[ALL + ["target_share", "carry_share", "offense_pct", "air_yards_share"]].agg(
    lambda x: x.ewm(halflife=4).mean().iloc[-1])
ew_now.columns = [f"ew_{c}" for c in ew_now.columns]
gcount = cur.groupby("player_id").size().rename("games_season")
last = last[["player_id", "player_display_name", "position", "team", "week"]].join(ew_now, on="player_id").join(gcount, on="player_id")
last = last[last.week >= last.team.map(latest_team_week) - 1]  # played in team's last 2 games
last["games_prior"] = 10
up = pd.read_csv(f"{OUT}/upcoming_games.csv")
opp_map = {**dict(zip(up.home_team, up.away_team)), **dict(zip(up.away_team, up.home_team))}
imp_map = {**dict(zip(up.home_team, up.implied_home)), **dict(zip(up.away_team, up.implied_away))}
gid_map = {**dict(zip(up.home_team, up.game_id)), **dict(zip(up.away_team, up.game_id))}
last["opponent_team"] = last.team.map(opp_map)
last = last.dropna(subset=["opponent_team"])
last["game_id"] = last.team.map(gid_map)
# current defense factors (full 2026 season)
pa26 = pos_allowed[pos_allowed.season == S]
lg26 = pa26.groupby("position")[ALL + ["fantasy_points_ppr"]].mean()
dvp = pa26.groupby(["opponent_team", "position"])[ALL + ["fantasy_points_ppr"]].mean()
dn = pa26.groupby(["opponent_team", "position"]).size()
dvp_out = []
for (tm, pos), row in dvp.iterrows():
    n = dn[(tm, pos)]
    d = dict(team=tm, position=pos, games=int(n))
    for s in ALL + ["fantasy_points_ppr"]:
        f = row[s] / lg26.loc[pos, s]
        d[f"allowed_{s}"] = float(row[s]); d[f"dfac_{s}"] = float(1 + (f - 1) * n / (n + 6))
    dvp_out.append(d)
dvp_df = pd.DataFrame(dvp_out)
dvp_df.to_csv(f"{OUT}/defense_vs_position.csv", index=False)
last = last.merge(dvp_df[["team", "position"] + [f"dfac_{s}" for s in ALL]].rename(columns={"team": "opponent_team"}),
                  on=["opponent_team", "position"], how="left")
tp = tg[(tg.season == S) & tg.pts.notna()].groupby("team").pts.agg(["mean", "count"])
last["pts_prior"] = last.team.map((tp["mean"] * tp["count"] + 22.5 * 4) / (tp["count"] + 4))
last["implied"] = last.team.map(imp_map)
last["env"] = (last.implied / last.pts_prior).clip(0.6, 1.6)

# injuries (week NEXT report)
inj = read_season(DATA, "injuries", S)
if inj is None:
    inj = pd.DataFrame(columns=["week", "full_name", "team", "report_status", "practice_status"])
inj_wk = inj[inj.week == NEXT].copy()
inj_wk["flag"] = np.where(inj_wk.report_status.isin(["Out", "Doubtful"]), inj_wk.report_status,
                          np.where(inj_wk.report_status.eq("Questionable"), "Questionable",
                                   np.where(inj_wk.practice_status.fillna("").str.contains("Did Not"), "DNP (early week)",
                                            np.where(inj_wk.practice_status.fillna("").str.contains("Limited"), "Limited (early week)", ""))))
inj_map = dict(zip(inj_wk.full_name + "|" + inj_wk.team, inj_wk.flag))
# also players on IR in latest roster weekly? use roster_weekly status
rw = read_season(DATA, "roster_weekly", S, usecols=lambda c: c in {"week", "team", "full_name", "status", "gsis_id"})
status_map = {}
if rw is not None:
    rw_last = rw[rw.week == rw.week.max()]
    status_map = dict(zip(rw_last.gsis_id, rw_last.status))
last["roster_status"] = last.player_id.map(status_map)
last["injury"] = (last.player_display_name + "|" + last.team).map(inj_map).fillna("")
last = last[~last.roster_status.isin(["RES", "INA", "CUT", "RET", "DEV"]) | last.roster_status.isna()]

props = []
for pos, stats in STATS.items():
    d = last[last.position == pos]
    d = eligible(d, pos)
    for s in stats:
        f = fit[f"{pos}:{s}"]
        p = project(d, s, f["a"], f["b"])
        for (idx, r), pv in zip(d.iterrows(), p):
            if not np.isfinite(pv) or pv <= 0:
                continue
            props.append(dict(player_id=r.player_id, player=r.player_display_name, position=pos, team=r.team,
                              opponent=r.opponent_team, game_id=r.game_id, stat=s, projection=float(pv),
                              floor70=float(pv * f["q"][0.3]), floor60=float(pv * f["q"][0.4]),
                              ceiling80=float(pv * f["q"][0.8]), recent_avg=float(r[f"ew_{s}"]),
                              def_factor=float(r[f"dfac_{s}"]) if pd.notna(r[f"dfac_{s}"]) else 1.0,
                              env=float(r.env), injury=r.injury,
                              target_share=float(r.ew_target_share), carry_share=float(r.ew_carry_share),
                              snap_pct=float(r.ew_offense_pct) if pd.notna(r.ew_offense_pct) else None))
props = pd.DataFrame(props)
# anytime TD probability
tdrows = props[props.stat == "tds"].copy()
props.loc[props.stat == "tds", "td_prob"] = np.clip(TDC[1] + TDC[0] * (1 - np.exp(-tdrows.projection.clip(0, 3))), 0.02, 0.75)
props.to_csv(f"{OUT}/prop_projections.csv", index=False)

# ---- usage trends (2026): last 3 games vs season ----
cur = cur.sort_values(["player_id", "week"])
agg = []
for pid, d in cur.groupby("player_id"):
    if len(d) < 5:
        continue
    pos = d.position.iloc[0]
    l3, rest = d.tail(3), d.iloc[:-3]
    row = dict(player_id=pid, player=d.player_display_name.iloc[-1], position=pos, team=d.team.iloc[-1], games=len(d))
    for c in ["target_share", "carry_share", "offense_pct", "air_yards_share", "targets", "carries", "receiving_yards",
              "rushing_yards", "passing_yards", "fantasy_points_ppr", "tds", "receptions", "attempts"]:
        row[f"{c}_season"] = float(d[c].mean()); row[f"{c}_l3"] = float(l3[c].mean()); row[f"{c}_prev"] = float(rest[c].mean())
    agg.append(row)
use = pd.DataFrame(agg)
use["ts_delta"] = use.target_share_l3 - use.target_share_prev
use["cs_delta"] = use.carry_share_l3 - use.carry_share_prev
use["snap_delta"] = use.offense_pct_l3 - use.offense_pct_prev
use["fp_delta"] = use.fantasy_points_ppr_l3 - use.fantasy_points_ppr_prev
use.to_csv(f"{OUT}/usage_trends.csv", index=False)

# ---- same-game correlations (2023-2026) ----
rec = pw[pw.season >= S - 3]
qb = rec[rec.position == "QB"].sort_values("attempts").groupby(["game_id", "team"]).tail(1)
def rank_role(pos, stat, k):
    d = rec[rec.position.isin(pos)].copy()
    d["rk"] = d.groupby(["game_id", "team"])[stat].rank(ascending=False, method="first")
    return d[d.rk == k]
wr1 = rec[rec.position.isin(["WR", "TE"])].copy()
# role by season-to-date target share (ew), not by outcome
wr1["rk"] = wr1.groupby(["game_id", "team"]).ew_target_share.rank(ascending=False, method="first")
rb1 = rec[rec.position == "RB"].copy(); rb1["rk"] = rb1.groupby(["game_id", "team"]).ew_carry_share.rank(ascending=False, method="first")
gm = g[["game_id", "home_team", "away_team", "home_score", "away_score"]]
qb = qb.merge(gm, on="game_id")
qb["margin"] = np.where(qb.team == qb.home_team, qb.home_score - qb.away_score, qb.away_score - qb.home_score)
qb["game_total"] = qb.home_score + qb.away_score
corr = []
def c(name, a, b, kind):
    m = a.merge(b, on=["game_id", "team"]) if kind == "same" else a.merge(b, left_on=["game_id", "opponent_team"], right_on=["game_id", "team"])
    x, y = m.iloc[:, 2].astype(float), m.iloc[:, 3].astype(float)
    corr.append(dict(pair=name, n=int(len(m)), r=float(np.corrcoef(x, y)[0, 1])))
Q = qb[["game_id", "team", "passing_yards"]]
c("QB pass yds ↔ his WR1 rec yds", Q, wr1[wr1.rk == 1][["game_id", "team", "receiving_yards"]], "same")
c("QB pass yds ↔ his WR2 rec yds", Q, wr1[wr1.rk == 2][["game_id", "team", "receiving_yards"]], "same")
c("QB pass yds ↔ his RB1 rush yds", Q, rb1[rb1.rk == 1][["game_id", "team", "rushing_yards"]], "same")
c("WR1 rec yds ↔ WR2 rec yds (same team)", wr1[wr1.rk == 1][["game_id", "team", "receiving_yards"]], wr1[wr1.rk == 2][["game_id", "team", "receiving_yards"]], "same")
c("RB1 rush yds ↔ team margin (game script)", rb1[rb1.rk == 1][["game_id", "team", "rushing_yards"]], qb[["game_id", "team", "margin"]], "same")
c("QB pass yds ↔ team margin", Q, qb[["game_id", "team", "margin"]], "same")
c("QB pass yds ↔ game total points", Q, qb[["game_id", "team", "game_total"]], "same")
c("RB1 carries ↔ team margin", rb1[rb1.rk == 1][["game_id", "team", "carries"]], qb[["game_id", "team", "margin"]], "same")
qo = qb[["game_id", "team", "opponent_team", "passing_yards"]]
m = qo.merge(qo, left_on=["game_id", "opponent_team"], right_on=["game_id", "team"])
corr.append(dict(pair="QB pass yds ↔ opposing QB pass yds (shootouts)", n=int(len(m)), r=float(np.corrcoef(m.passing_yards_x, m.passing_yards_y)[0, 1])))
r1 = rb1[rb1.rk == 1][["game_id", "team", "opponent_team", "rushing_yards"]]
m = r1.merge(qo, left_on=["game_id", "opponent_team"], right_on=["game_id", "team"])
corr.append(dict(pair="RB1 rush yds ↔ opposing QB pass yds", n=int(len(m)), r=float(np.corrcoef(m.rushing_yards, m.passing_yards)[0, 1])))
w1 = wr1[wr1.rk == 1][["game_id", "team", "receiving_yards", "receptions"]]
corr.append(dict(pair="WR1 receptions ↔ WR1 rec yds", n=int(len(w1)), r=float(np.corrcoef(w1.receptions, w1.receiving_yards)[0, 1])))
pd.DataFrame(corr).to_csv(f"{OUT}/correlations.csv", index=False)

# stability: how sticky is each usage metric week to week (r between ew prior and actual)
st = []
for s, pos in [("target_share", ["WR", "TE"]), ("carry_share", ["RB"]), ("offense_pct", ["WR", "TE", "RB"]),
               ("receiving_yards", ["WR", "TE"]), ("rushing_yards", ["RB"]), ("passing_yards", ["QB"]), ("tds", ["RB", "WR", "TE"])]:
    d = pw[(pw.season.isin([TRAIN, LAST])) & pw.position.isin(pos) & (pw.games_prior >= 4)].dropna(subset=[f"ew_{s}", s])
    d = d[d[f"ew_{s}"] > 0]
    st.append(dict(metric=s, positions="/".join(pos), r=float(np.corrcoef(d[f"ew_{s}"], d[s])[0, 1]), n=int(len(d))))
pd.DataFrame(st).to_csv(f"{OUT}/stability.csv", index=False)
print(pd.DataFrame(bt_rows).round(3).to_string())
print(td_cal)
print(pd.DataFrame(corr).round(3).to_string())
print(pd.DataFrame(st).round(3).to_string())
print(props.shape, props.groupby("position").player.nunique())
