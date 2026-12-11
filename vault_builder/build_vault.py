"""Build the Obsidian vault + 3D graph data from analysis outputs.
Usage: python3 build_vault.py DATA_DIR OUT_DIR VAULT_DIR"""
import sys, os, json, re, shutil
import numpy as np, pandas as pd

DATA, OUT, V = sys.argv[1], sys.argv[2], sys.argv[3]
if os.path.exists(V):
    shutil.rmtree(V)
TEAM = {"ARI": "Cardinals", "ATL": "Falcons", "BAL": "Ravens", "BUF": "Bills", "CAR": "Panthers", "CHI": "Bears",
        "CIN": "Bengals", "CLE": "Browns", "DAL": "Cowboys", "DEN": "Broncos", "DET": "Lions", "GB": "Packers",
        "HOU": "Texans", "IND": "Colts", "JAX": "Jaguars", "KC": "Chiefs", "LA": "Rams", "LAC": "Chargers",
        "LV": "Raiders", "MIA": "Dolphins", "MIN": "Vikings", "NE": "Patriots", "NO": "Saints", "NYG": "Giants",
        "NYJ": "Jets", "PHI": "Eagles", "PIT": "Steelers", "SEA": "Seahawks", "SF": "49ers", "TB": "Buccaneers",
        "TEN": "Titans", "WAS": "Commanders"}
meta = json.load(open(f"{OUT}/meta.json")); WK = meta["next_week"]
if WK is None:
    print("No upcoming games: vault not rebuilt."); sys.exit(0)
rat = pd.read_csv(f"{OUT}/team_ratings.csv").set_index("team")
for c in ['w','l','t']:
    rat[c] = rat[c].astype(int)
ats = pd.read_csv(f"{OUT}/team_ats.csv").set_index("team")
up = pd.read_csv(f"{OUT}/upcoming_games.csv")
props = pd.read_csv(f"{OUT}/prop_projections.csv")
use = pd.read_csv(f"{OUT}/usage_trends.csv")
dvp = pd.read_csv(f"{OUT}/defense_vs_position.csv")
corr = pd.read_csv(f"{OUT}/correlations.csv")
stab = pd.read_csv(f"{OUT}/stability.csv")
pbt = pd.read_csv(f"{OUT}/prop_backtest.csv")
gbt = json.load(open(f"{OUT}/backtest_games.json"))
mt = json.load(open(f"{OUT}/market_tendencies.json"))
m26 = json.load(open(f"{OUT}/market_current.json"))
tdc = pd.read_csv(f"{OUT}/td_calibration.csv")
upd = open(f"{DATA}/last_updated.txt").read().strip()
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import read_season
inj = read_season(DATA, "injuries", meta["season"])
if inj is None:
    inj = pd.DataFrame(columns=["week", "full_name", "team", "position", "report_status", "practice_status", "report_primary_injury", "practice_primary_injury"])
inj = inj[inj.week == WK]
import datetime
TODAY = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=5)).strftime("%Y-%m-%d")
TDK = json.load(open(f"{OUT}/td_cal_coefs.json"))
S = meta["season"]; LAST = meta["last"]; TRAIN = LAST - 1; MY = meta["market_years"]
def rr(metric): return float(stab.set_index("metric").loc[metric, "r"])
def cr(key): return float(corr[corr.pair.str.startswith(key)].r.iloc[0])
def tend(name): return next(d for d in mt["tendencies"] if d["name"] == name)
R_TS, R_CS, R_SNAP, R_TD = rr("target_share"), rr("carry_share"), rr("offense_pct"), rr("tds")
R_STACK, R_WR12, R_SCRIPT, R_SHOOT = cr("QB pass yds ↔ his WR1"), cr("WR1 rec yds ↔ WR2"), cr("RB1 rush yds ↔ team margin"), cr("QB pass yds ↔ opposing")
PRIME, WIND, COLD = tend("Primetime games over"), tend("Outdoor wind 15+ mph over"), tend("Outdoor temp 32F or less over")
BYE, DIVDOG, BIGFAV = tend("Team off bye vs non-bye ATS"), tend("Divisional underdogs ATS"), tend("Big favorites (7+) ATS")
KM = mt["key_margins"]; K3, K7 = KM.get("3", 0), KM.get("7", 0)
FL = pbt[pbt.stat != "tds"].floor70_hit_2025
FLO, FHI = FL.min(), FL.max()
NSEAS = LAST - 2018 + 1
def P(x): return f"{100 * x:.0f}%"


def safe(s):
    return re.sub(r"[^A-Za-z0-9 \-]", "", s).strip()
def tn(t):
    return f"{t} {TEAM[t]}"
def tl(t):
    return f"[[{tn(t)}]]"
def pl(name):
    s = safe(name)
    return f"[[{s}]]" if s == name else f"[[{s}|{name}]]"
def gname(a, h):
    return f"Wk{WK} {a} at {h}"
def gl(a, h):
    return f"[[{gname(a, h)}]]"
def cl(c, label=None):
    return f"[[{c}|{label}]]" if label else f"[[{c}]]"
def pct(x, d=0):
    return f"{100 * x:.{d}f}%"
def sgn(x, d=1):
    return f"{x:+.{d}f}"
def write(path, text):
    p = os.path.join(V, path); os.makedirs(os.path.dirname(p), exist_ok=True)
    open(p, "w", encoding="utf-8").write(text.strip() + "\n")
def fm(**kw):
    lines = ["---"]
    for k, v in kw.items():
        if isinstance(v, list):
            lines.append(f"{k}: [{', '.join(json.dumps(x) for x in v)}]")
        else:
            lines.append(f"{k}: {json.dumps(v) if isinstance(v, str) else v}")
    return "\n".join(lines + ["---", ""])

STATLBL = {"passing_yards": "Pass yds", "completions": "Completions", "attempts": "Pass attempts", "passing_tds": "Pass TDs",
           "rushing_yards": "Rush yds", "carries": "Carries", "receptions": "Receptions", "receiving_yards": "Rec yds",
           "rush_rec_yds": "Rush+rec yds", "targets": "Targets", "tds": "Anytime TD"}
MAIN = {"QB": "passing_yards", "RB": "rushing_yards", "WR": "receiving_yards", "TE": "receiving_yards"}

# ---------------- graph store ----------------
nodes, edges = {}, []
def node(id, type, label, summary="", group=None, size=1.0, note=None):
    nodes[id] = dict(id=id, type=type, label=label, summary=summary, group=group or type, size=size, note=note or label)
def edge(a, b, kind, label=""):
    edges.append(dict(source=a, target=b, kind=kind, label=label))

# ---------------- concepts ----------------
CONCEPTS = {
 "EPA per Play": "Expected Points Added per play: how much each snap moves a team's expected score. The best single number for how good an offense or defense is. Ratings here are opponent-adjusted.",
 "Pace": "Plays per game. Fast teams create more chances for every player's yards and catches; slow teams shrink prop totals.",
 "Pass Rate": "Share of plays that are dropbacks. Pass-heavy teams feed WR/TE props; run-heavy teams feed RB carries.",
 "Target Share": f"Share of team targets a player gets. Very sticky week to week (r = {R_TS:.2f}), so it is one of the most trustworthy inputs for receiving props.",
 "Carry Share": f"Share of team carries. One of the stickiest usage numbers in the data (r = {R_CS:.2f}). A lead back's carry share is the backbone of rushing props.",
 "Snap Share": f"Share of offensive snaps. Sticky (r = {R_SNAP:.2f}). Players who are on the field nearly every snap are the safest prop targets.",
 "Game Script": f"Whether a team is leading or trailing. Leading teams run more: RB1 rush yards correlate {R_SCRIPT:+.2f} with team margin.",
 "Implied Team Total": "Points a team is expected to score, from the spread and total. Used to scale every projection for the game environment.",
 "Defense vs Position": "How much a defense gives up to QBs, RBs, WRs and TEs versus league average, shrunk toward average for small samples.",
 "Pass Funnel Defense": "A defense that stops the run but leaks through the air. Opponents tend to throw more against it.",
 "Run Funnel Defense": "A defense that stops the pass but is soft on the ground. Opponents tend to lean on the run.",
 "QB-WR Stack": f"A QB and his top receiver rise and fall together: QB pass yards vs WR1 receiving yards correlate {R_STACK:+.2f}. Best same-game parlay pairing.",
 "Shootout": f"When both teams score a lot. Opposing QBs' pass yards are only weakly linked ({R_SHOOT:+.2f}), so 'both QBs over' parlays are less connected than people think.",
 "WR1 and WR2 Independence": f"A team's top two receivers barely move together (r = {R_WR12:+.2f}). Pairing them in a parlay adds risk without correlation help.",
 "Primetime Unders": f"Primetime games went under {P(1 - PRIME['rate'])} of the time from {MY} ({PRIME['n']} games), one of the few lasting totals tendencies.",
 "Wind and Cold": f"Wind of 15+ mph ({P(1 - WIND['rate'])} unders) and temperatures at or below freezing ({P(1 - COLD['rate'])} unders) push games under, {MY}.",
 "Key Numbers": f"{P(K3)} of NFL games end with a 3-point margin and {P(K7)} with 7. Lines that cross 3 or 7 matter more than others.",
 "Market Efficiency": f"Closing spreads beat this project's own game model (average miss {gbt['mae_market']:.1f} vs {gbt['mae_model']:.1f} points). Side and total edges from a stats model alone didn't win against the spread in {NSEAS} seasons of testing.",
 "Floor Lines": f"A player's 70% floor line is the number he cleared about 70% of the time in testing on the {LAST} season ({P(FLO)}-{P(FHI)} by stat). A sportsbook alt line at or below the floor is a Lockd best-bet candidate.",
 "TD Variance": f"Touchdowns are the noisiest stat (r = {R_TD:.2f} week to week). Raw TD odds are overconfident at the top end, so they are calibrated down here.",
 "Rest and Byes": f"Teams off a bye covered {100 * BYE['rate']:.1f}% against non-bye teams ({BYE['n']} games), so rest alone is not an edge.",
 "Divisional Games": f"Divisional underdogs covered {100 * DIVDOG['rate']:.1f}% ({DIVDOG['n']} games), a small lean at most.",
 "Injuries": "Early-week practice reports (DNP / Limited) flagged on every player. Re-check the final Friday report before locking picks.",
 "Usage Trend": "How a player's role in the last 3 games compares with earlier in the season. Rising roles usually lead the betting lines.",
 "Big Favorites": f"Favorites of 7+ points win straight up far more often than they cover: they covered only {100 * BIGFAV['rate']:.1f}% ({BIGFAV['n']} games, {MY}).",
}
for c, d in CONCEPTS.items():
    node(f"c:{c}", "concept", c, d, size=1.6)

# ---------------- team derived tags ----------------
team_tags = {}
for t, r in rat.iterrows():
    tags = []
    if r.off_epa_rank <= 8: tags.append(("Elite offense", "EPA per Play"))
    if r.off_epa_rank >= 25: tags.append(("Weak offense", "EPA per Play"))
    if r.def_epa_rank <= 8: tags.append(("Elite defense", "EPA per Play"))
    if r.def_epa_rank >= 25: tags.append(("Weak defense", "EPA per Play"))
    if r.pass_rate_rank <= 8: tags.append(("Pass-heavy", "Pass Rate"))
    if r.pass_rate_rank >= 25: tags.append(("Run-heavy", "Pass Rate"))
    if r.plays_pg_rank <= 8: tags.append(("Fast pace", "Pace"))
    if r.plays_pg_rank >= 25: tags.append(("Slow pace", "Pace"))
    if r.def_rush_epa_rank <= 10 and r.def_pass_epa_rank >= 20: tags.append(("Pass funnel D", "Pass Funnel Defense"))
    if r.def_pass_epa_rank <= 10 and r.def_rush_epa_rank >= 20: tags.append(("Run funnel D", "Run Funnel Defense"))
    a = ats.loc[t]
    if a.ats_w - a.ats_l >= 4: tags.append(("ATS covering team", "Market Efficiency"))
    if a.ats_l - a.ats_w >= 4: tags.append(("ATS fade team", "Market Efficiency"))
    if a.over - a.under >= 4: tags.append(("Overs team", "Implied Team Total"))
    if a.under - a.over >= 4: tags.append(("Unders team", "Implied Team Total"))
    if r.last3_margin >= 9: tags.append(("Hot (last 3)", "Game Script"))
    if r.last3_margin <= -9: tags.append(("Cold (last 3)", "Game Script"))
    team_tags[t] = tags

TAGNODES = {}
for t, tags in team_tags.items():
    for lab, con in tags:
        tid = f"tag:{lab}"
        if tid not in TAGNODES:
            TAGNODES[tid] = con
            node(tid, "trend", lab, f"Teams flagged '{lab}' ({S} through week {WK - 1}).", size=1.2, note="Team Tags")
            edge(tid, f"c:{con}", "explains")

# ---------------- game predictions ----------------
games_info = []
for g in up.itertuples():
    a, h = g.away_team, g.home_team
    fav = h if g.blend_margin > 0 else a
    win_p = g.home_win_prob if fav == h else 1 - g.home_win_prob
    lean_pts = g.blend_margin - g.spread_line
    played = str(g.gameday) < TODAY
    games_info.append(dict(g=g, a=a, h=h, fav=fav, win_p=win_p, lean=lean_pts, played=played))

# per game prop picks
props["inj"] = props.injury.fillna("")
inj_detail = {}
for r in inj.itertuples():
    det = r.report_status if isinstance(r.report_status, str) else (r.practice_status if isinstance(r.practice_status, str) else "")
    why = r.report_primary_injury if isinstance(r.report_primary_injury, str) else (r.practice_primary_injury if isinstance(r.practice_primary_injury, str) else "")
    inj_detail[(r.full_name, r.team)] = (det, why)
def inj_txt(name, team):
    d = inj_detail.get((name, team))
    if not d: return ""
    det, why = d
    if "resting" in str(why).lower(): return f"Rest day ({det.replace('Did Not Participate In Practice', 'DNP')})"
    det = det.replace("Did Not Participate In Practice", "DNP").replace("Limited Participation in Practice", "Limited").replace("Full Participation in Practice", "Full")
    return f"{det}: {why}" if why else det
props["inj_txt"] = [inj_txt(p, t) for p, t in zip(props.player, props.team)]
def risky(txt):
    return any(k in txt for k in ["Out", "Doubtful", "DNP"]) and "Rest day" not in txt

# Safest floor list: core stats, stable roles, no injury risk
core = props[props.stat.isin(["passing_yards", "rushing_yards", "receiving_yards", "receptions", "completions", "carries", "rush_rec_yds"])].copy()
core = core[~core.inj_txt.apply(risky)]
core = core[(core.snap_pct.fillna(0) >= 0.6) | (core.position == "QB")]
# confidence score: role stickiness + matchup + environment (floor already ~70%)
core["boost"] = (core.def_factor.clip(0.8, 1.25) - 1) * 0.6 + (core.env.clip(0.8, 1.25) - 1) * 0.4 + (core.snap_pct.fillna(0.9) - 0.75) * 0.2
core = core[core.floor70 >= core.stat.map({"passing_yards": 150, "rushing_yards": 25, "receiving_yards": 25, "receptions": 2,
                                           "completions": 12, "carries": 8, "rush_rec_yds": 35}).fillna(0)]
core = core.sort_values("boost", ascending=False)
best_floors = core.groupby("player").head(1).head(30)

def fmt_line(v, stat):
    # cleared means actual >= v; for whole-number stats that is Over (ceil(v) - 0.5)
    return f"o{max(0.5, np.ceil(v - 1e-9) - 0.5):.1f}"

# ---------------- write notes ----------------
# Home
best_tbl = "\n".join(f"| {pl(r.player)} | {r.team} vs {r.opponent} | {STATLBL[r.stat]} | {fmt_line(r.floor70, r.stat)} | {r.projection:.1f} | {r.def_factor:.2f} | {r.inj_txt or '-'} |"
                     for r in best_floors.head(12).itertuples())
home = fm(type="home", updated=upd) + f"""# Lockd Data Vault

Built from the **lockd-data** GitHub repo (nflverse files, last refreshed {upd}). Every number here was computed from those files. The 3D idea map is in [[Lockd 3D Map]].

> [!info] How to read this vault
> Start with [[Week {WK} Predictions]] for picks, [[Week {WK} Floor Lines]] for the safest props, and [[Lessons for Lockd]] for what the data says about the app's rules. Open Graph view (Ctrl+G) to see every connection.

## This week
- [[Week {WK} Predictions]]: all {len(up)} games with projected scores, win chances and leans
- [[Week {WK} Floor Lines]]: props each player clears about 70% of the time
- [[Week {WK} Injury Watch]]
- Games: {", ".join(gl(x['a'], x['h']) for x in games_info)}

## Trends and patterns
- [[Power Ratings]]: opponent-adjusted team strength
- [[Betting Records {S}]]: ATS and over/under by team
- [[Market Tendencies]]: what has and hasn't worked against the lines, {MY}
- [[Defense vs Position]]: who gives up what
- [[Usage Risers and Fallers]]
- [[Same-Game Connections]]: which props move together (for parlays)
- [[What Sticks Week to Week]]
- [[Team Tags]]

## Models
- [[Game Model Backtest]] · [[Prop Model Backtest]] · [[How Predictions Are Made]] · [[Lessons for Lockd]]

## Ideas (concepts)
{" · ".join(cl(c) for c in CONCEPTS)}

## Data
- [[Data Sources]]

## Top floor lines this week
| Player | Game | Prop | 70% floor | Projection | Matchup factor | Injury note |
|---|---|---|---|---|---|---|
{best_tbl}
"""
write("Home.md", home)
node("hub:home", "hub", "Lockd Data Vault", "Home note of the vault.", size=3, note="Home")

# Concepts notes
concept_members = {c: [] for c in CONCEPTS}
for t, tags in team_tags.items():
    for lab, con in tags:
        concept_members[con].append(f"{tl(t)} ({lab})")
for c, d in CONCEPTS.items():
    mem = concept_members.get(c, [])
    write(f"Concepts/{c}.md", fm(type="concept", tags=["concept"]) + f"# {c}\n\n{d}\n\n" +
          ("## Teams connected\n" + "\n".join(f"- {m}" for m in mem) + "\n" if mem else "") +
          f"\nBack to [[Home]]\n")
    edge("hub:home", f"c:{c}", "has idea")

# Team tags note
tt = "\n".join(f"### {lab}\n" + ", ".join(tl(t) for t, tags in team_tags.items() if lab in [x[0] for x in tags]) +
               f"\nIdea: {cl(con)}\n" for lab, con in sorted({x for v in team_tags.values() for x in v}))
write("Trends/Team Tags.md", fm(type="trend") + f"# Team Tags\n\nAutomatic labels from {S} data through week {WK - 1}. Ranks are out of 32.\n\n{tt}")

# Power ratings
rt = rat.sort_values("rating", ascending=False)
rows = "\n".join(f"| {int(r['rank'])} | {tl(t)} | {int(r.w)}-{int(r.l)}{'-' + str(int(r.t)) if r.t else ''} | {sgn(r.rating)} | {int(r.off_epa_rank)} | {int(r.def_epa_rank)} | {r.pf_pg:.1f} | {r.pa_pg:.1f} | {sgn(r.last3_margin)} |"
                 for t, r in rt.iterrows())
write("Trends/Power Ratings.md", fm(type="trend") + f"""# Power Ratings ({S}, before week {WK})

**Rating** = points better than an average team on a neutral field, adjusted for opponents and weighted toward recent games. Offense and defense ranks use opponent-adjusted [[EPA per Play]].

| Rank | Team | Record | Rating | Off EPA rank | Def EPA rank | Pts for/g | Pts against/g | Last 3 avg margin |
|---|---|---|---|---|---|---|---|---|
{rows}

## Patterns worth knowing
- Records lie a little: {", ".join(tl(t) for t, r in rat.iterrows() if r['rank'] <= 12 and r.w - r.l <= 2)} rate better than their records; {", ".join(tl(t) for t, r in rat.iterrows() if r['rank'] >= 18 and r.w - r.l >= 1)} rate worse than theirs.
- Best offense: {tl(rat.off_epa.idxmax())}. Best defense: {tl(rat.def_epa.idxmax())}.
""")
node("trend:power", "trend", "Power Ratings", f"Opponent-adjusted team strength, {S}.", size=1.8, note="Power Ratings")
edge("hub:home", "trend:power", "has trend"); edge("trend:power", "c:EPA per Play", "uses")

# Betting records
rows = "\n".join(f"| {tl(t)} | {a.ats_w}-{a.ats_l}-{a.ats_p} | {sgn(a.avg_cover)} | {a.fav_ats} | {a.dog_ats} | {a.over}-{a.under}-{a.ou_push} | {sgn(a.avg_ou)} |"
                 for t, a in ats.sort_values("avg_cover", ascending=False).iterrows())
write(f"Trends/Betting Records {S}.md", fm(type="trend") + f"""# Betting Records {S}

League-wide in {S}: home teams covered {pct(m26['home_cover']['rate'])}, favorites covered {pct(m26['fav_cover']['rate'])}, and overs hit {pct(m26['over']['rate'])}. Games averaged {m26['avg_total']:.1f} points against an average total of {m26['avg_line']:.1f}.

| Team | ATS (W-L-P) | Avg cover margin | As favorite | As underdog | Over-Under-Push | Avg vs total |
|---|---|---|---|---|---|---|
{rows}

> [!warning] Records like these mostly don't carry forward. See [[Market Efficiency]] and [[Game Model Backtest]].
""")
node("trend:ats", "trend", f"Betting Records {S}", "ATS and O/U by team.", size=1.6, note=f"Betting Records {S}")
edge("hub:home", "trend:ats", "has trend"); edge("trend:ats", "c:Market Efficiency", "relates")

# Market tendencies
rows = "\n".join(f"| {d['name']} | {d['side']} | {pct(d['rate'], 1)} | {d['n']} | {'Yes' if abs(d['rate'] - 0.5) >= 0.03 and d['n'] >= 150 else 'No'} |" for d in mt["tendencies"])
ks = ", ".join(f"{k} pts: {pct(v, 1)}" for k, v in list(mt["key_margins"].items())[:6])
fs = "\n".join(f"| {d['spread']} | {pct(d['fav_win'])} | {d['n']} |" for d in mt["fav_su_by_spread"])
write("Trends/Market Tendencies.md", fm(type="trend") + f"""# Market Tendencies ({MY} regular seasons)

Break-even at standard -110 prices is **52.4%**. A tendency only matters if it clears that by a real margin over a big sample.

| Situation | Bet side | Hit rate | Games | Strong enough to matter? |
|---|---|---|---|---|
{rows}

## What stands out
- {cl("Primetime Unders")}: primetime games went under {pct(1 - [d for d in mt['tendencies'] if d['name'] == 'Primetime games over'][0]['rate'], 1)}.
- {cl("Wind and Cold")}: wind 15+ mph and freezing games both went under about {P(1 - (WIND['rate'] + COLD['rate']) / 2)}.
- Almost everything else (home teams, favorites, byes, December) sits near 50%: the market prices them in.

## {cl("Key Numbers")}
Most common final margins: {ks}.

## How often favorites win outright
| Spread | Favorite wins | Games |
|---|---|---|
{fs}
""")
node("trend:market", "trend", "Market Tendencies", f"Situational ATS/OU rates {MY}.", size=1.8, note="Market Tendencies")
edge("hub:home", "trend:market", "has trend")
for c in ["Primetime Unders", "Wind and Cold", "Key Numbers", "Rest and Byes", "Divisional Games", "Big Favorites", "Market Efficiency"]:
    edge("trend:market", f"c:{c}", "shows")

# Defense vs position
dv = dvp.copy()
parts = []
for pos, stat in [("QB", "passing_yards"), ("RB", "rushing_yards"), ("WR", "receiving_yards"), ("TE", "receiving_yards")]:
    d = dv[dv.position == pos].sort_values(f"allowed_{stat}", ascending=False)
    rows = "\n".join(f"| {i + 1} | {tl(r.team)} | {r[f'allowed_{stat}']:.1f} | {r.allowed_fantasy_points_ppr:.1f} | {r[f'dfac_{stat}']:.2f} |" for i, (_, r) in enumerate(d.iterrows()))
    parts.append(f"## {pos}s ({STATLBL[stat]} allowed per game)\nRank 1 = gives up the most.\n\n| Rank | Defense | {STATLBL[stat]}/g | PPR pts/g | Matchup factor |\n|---|---|---|---|---|\n{rows}\n")
write("Trends/Defense vs Position.md", fm(type="trend") + f"""# Defense vs Position ({S})

**Matchup factor** = how much this defense allows compared with league average, shrunk toward 1.00 for small samples. Above 1.10 is a plus matchup, below 0.90 is a tough one. Idea: {cl("Defense vs Position")}.

""" + "\n".join(parts))
node("trend:dvp", "trend", "Defense vs Position", "Yards/points allowed by position.", size=1.8, note="Defense vs Position")
edge("hub:home", "trend:dvp", "has trend"); edge("trend:dvp", "c:Defense vs Position", "uses")

# Usage risers / fallers
uw = use[use.position.isin(["WR", "TE"])]; ur = use[use.position == "RB"]
def urow(r, k):
    return f"| {pl(r.player)} | {r.position} | {tl(r.team)} | {pct(r[k + '_prev'])} | {pct(r[k + '_l3'])} | {sgn(100 * (r[k + '_l3'] - r[k + '_prev']), 0)} pts |"
rise_t = "\n".join(urow(r, "target_share") for _, r in uw.sort_values("ts_delta", ascending=False).head(12).iterrows())
fall_t = "\n".join(urow(r, "target_share") for _, r in uw.sort_values("ts_delta").head(10).iterrows())
rise_c = "\n".join(urow(r, "carry_share") for _, r in ur.sort_values("cs_delta", ascending=False).head(8).iterrows())
fall_c = "\n".join(urow(r, "carry_share") for _, r in ur.sort_values("cs_delta").head(8).iterrows())
H = "| Player | Pos | Team | Before | Last 3 games | Change |\n|---|---|---|---|---|---|\n"
write("Trends/Usage Risers and Fallers.md", fm(type="trend") + f"""# Usage Risers and Fallers

Role in the last 3 games versus earlier in {S}. Ideas: {cl("Usage Trend")}, {cl("Target Share")}, {cl("Carry Share")}.

## Target share risers (WR/TE)
{H}{rise_t}

## Target share fallers
{H}{fall_t}

## Carry share risers (RB)
{H}{rise_c}

## Carry share fallers
{H}{fall_c}
""")
node("trend:usage", "trend", "Usage Risers and Fallers", "Role changes, last 3 games.", size=1.6, note="Usage Risers and Fallers")
edge("hub:home", "trend:usage", "has trend")
for c in ["Usage Trend", "Target Share", "Carry Share"]:
    edge("trend:usage", f"c:{c}", "uses")
risers = set(uw.sort_values("ts_delta", ascending=False).head(12).player) | set(ur.sort_values("cs_delta", ascending=False).head(8).player)
fallers = set(uw.sort_values("ts_delta").head(10).player) | set(ur.sort_values("cs_delta").head(8).player)

# Correlations
rows = "\n".join(f"| {r.pair} | {r.r:+.2f} | {r.n} | {'Strong' if abs(r.r) >= .4 else 'Moderate' if abs(r.r) >= .2 else 'Weak'} |" for r in corr.sort_values("r", ascending=False).itertuples())
write("Trends/Same-Game Connections.md", fm(type="trend") + f"""# Same-Game Connections

How player stats move together in the same game ({S - 3}-{S}). Roles (WR1, RB1) are set by **prior** usage, not by who had the best game. r runs from -1 to +1.

| Pair | r | Games | Link |
|---|---|---|---|
{rows}

## What this means for Lockd parlays
- **Stack a QB with his WR1** ({cl("QB-WR Stack")}): the strongest link in the data. A same-game parlay of both overs is more likely than the book's independent math assumes.
- **Don't pair WR1 and WR2 overs** ({cl("WR1 and WR2 Independence")}): they're nearly unrelated.
- **RB1 rushing + his team winning** ({cl("Game Script")}): leading teams run. RB rush overs pair well with that team's moneyline or spread.
- **'Both QBs over' shootout parlays** ({cl("Shootout")}): weaker link than it feels ({R_SHOOT:+.2f}).
""")
node("trend:corr", "trend", "Same-Game Connections", "Prop correlations for parlays.", size=1.8, note="Same-Game Connections")
edge("hub:home", "trend:corr", "has trend")
for c in ["QB-WR Stack", "WR1 and WR2 Independence", "Game Script", "Shootout"]:
    edge("trend:corr", f"c:{c}", "shows")

rows = "\n".join(f"| {r.metric.replace('_', ' ')} | {r.positions} | {r.r:.2f} | {r.n} |" for r in stab.sort_values("r", ascending=False).itertuples())
write("Trends/What Sticks Week to Week.md", fm(type="trend") + f"""# What Sticks Week to Week

Correlation between a player's recent weighted average and his next game ({TRAIN}-{LAST}). Higher = more predictable.

| Metric | Positions | r | Player-games |
|---|---|---|---|
{rows}

**Takeaway:** usage ({cl("Snap Share")}, {cl("Carry Share")}, {cl("Target Share")}) is far more predictable than yards, and yards are far more predictable than touchdowns ({cl("TD Variance")}). Build picks on usage first.
""")
node("trend:stick", "trend", "What Sticks Week to Week", "Stability of each stat.", size=1.5, note="What Sticks Week to Week")
edge("hub:home", "trend:stick", "has trend")
for c in ["Snap Share", "Carry Share", "Target Share", "TD Variance"]:
    edge("trend:stick", f"c:{c}", "shows")

# Backtests
ats_rows = "\n".join(f"| {d['edge']}+ pts | {d['n']} | {pct(d['win'], 1)} |" for d in gbt["ats_by_edge"])
tot_rows = "\n".join(f"| {d['edge']}+ pts | {d['n']} | {pct(d['win'], 1)} |" for d in gbt["totals_by_edge"])
bys = "\n".join(f"| {d['season']} | {d['mae_model']:.2f} | {d['mae_market']:.2f} |" for d in gbt["by_season"])
write("Models/Game Model Backtest.md", fm(type="model") + f"""# Game Model Backtest

Tested on {gbt['games']} games ({gbt['seasons']}), using only information available before each game. The model was fit on 2006-2017 and never saw the test years.

| Measure | This model | Closing line | Blend (model + line) |
|---|---|---|---|
| Average miss on margin (pts) | {gbt['mae_model']:.2f} | {gbt['mae_market']:.2f} | {gbt['mae_blend']:.2f} |
| Picked the winner | {pct(gbt['su_model'], 1)} | {pct(gbt['su_market'], 1)} | |
| Average miss on total (pts) | {gbt['total_mae_model']:.2f} | {gbt['total_mae_market']:.2f} | |

## Betting the model's disagreements
Against the spread, when the model differed from the line by:

| Edge | Bets | Won |
|---|---|---|
{ats_rows}

Totals, when the model differed by:

| Edge | Bets | Won |
|---|---|---|
{tot_rows}

## By season (average margin miss)
| Season | Model | Market |
|---|---|---|
{bys}

> [!important] Verdict
> The closing line is better than a stats-only game model every single season, and the model's disagreements win about 50%, below the 52.4% needed. Lockd should **not** post side or total picks from its own model. Game predictions in this vault start from the market and only lean slightly. See {cl("Market Efficiency")}.
""")
node("model:game", "model", "Game Model Backtest", f"Model vs closing line, 2018-{LAST}.", size=1.6, note="Game Model Backtest")
edge("hub:home", "model:game", "has model"); edge("model:game", "c:Market Efficiency", "proves")

rows = "\n".join(f"| {r.pos} | {STATLBL[r.stat]} | {r.n_test} | {r.mae_model:.2f} | {r.mae_recent_avg:.2f} | {pct(r.floor70_hit_2025)} | {pct(r.floor60_hit_2025)} |"
                 for r in pbt[pbt.stat != "tds"].itertuples())
tdr = "\n".join(f"| {r.p_td} | {r.n} | {pct(r.pred)} | {pct(r.actual)} |" for r in tdc.itertuples())
write("Models/Prop Model Backtest.md", fm(type="model") + f"""# Prop Model Backtest

Settings were fit on {TRAIN} and tested on {LAST}, using only games before each one.

| Pos | Stat | Test games | Avg miss (model) | Avg miss (recent average only) | Cleared 70% floor | Cleared 60% line |
|---|---|---|---|---|---|---|
{rows}

**What it shows**
- The **70% floor lines hold up**: players cleared them {P(FLO)}-{P(FHI)} of the time in a season the model never saw. That's the number to compare with sportsbook alt lines. See {cl("Floor Lines")}.
- Matchup and game-environment adjustments help only a little over a player's own recent average. Usage drives props; matchups fine-tune them.
- The 60% line came in a bit under 60% for receivers, so it's shown for reference only.

## Anytime TD calibration ({LAST}, before adjustment)
| Raw TD chance | Players | Predicted | Actually scored |
|---|---|---|---|
{tdr}

Raw TD chances were too high at the top and too low at the bottom, so every TD chance in this vault is adjusted with a fitted line (about {TDK['intercept']:.2f} + {TDK['slope']:.2f} × raw). See {cl("TD Variance")}.
""")
node("model:prop", "model", "Prop Model Backtest", f"Prop projections tested on {LAST}.", size=1.6, note="Prop Model Backtest")
edge("hub:home", "model:prop", "has model"); edge("model:prop", "c:Floor Lines", "proves"); edge("model:prop", "c:TD Variance", "proves")

write("Models/How Predictions Are Made.md", fm(type="model") + f"""# How Predictions Are Made

## Games
1. **Ratings:** points-based ratings (with home field), opponent-adjusted {cl("EPA per Play")} for offense and defense, weighted toward recent games, plus late last season at low weight.
2. **Model margin:** ratings + EPA gap + rest difference, fit on 2006-2017.
3. **Final prediction:** {gbt['blend_coefs'][1]:.2f} × closing line + {gbt['blend_coefs'][2]:.2f} × model (fitted blend), because the line is better on its own ([[Game Model Backtest]]).
4. **Chances:** win, cover and over chances use the spread of past errors (about {meta['sd_margin']:.1f} pts for margin, {meta['sd_total']:.1f} for totals).

## Props
1. **Recent average:** each stat weighted toward recent games (half-life 4 games, carries over from last season).
2. **Matchup:** times the opponent's {cl("Defense vs Position")} factor (weight fit per stat).
3. **Environment:** times the team's {cl("Implied Team Total")} versus its usual scoring.
4. **Floor line:** projection × the stat's 30th-percentile ratio from {TRAIN} = the line cleared ~70% of the time ({cl("Floor Lines")}).
5. **Injuries:** players listed Out/Doubtful or not practicing are left off the safest lists ({cl("Injuries")}).

Data: [[Data Sources]].
""")
node("model:how", "model", "How Predictions Are Made", "Method.", size=1.4, note="How Predictions Are Made")
edge("hub:home", "model:how", "has model")
for c in ["EPA per Play", "Defense vs Position", "Implied Team Total", "Floor Lines", "Injuries"]:
    edge("model:how", f"c:{c}", "uses")

write("Models/Lessons for Lockd.md", fm(type="model") + f"""# Lessons for Lockd

What the data says about the app's rules (current rules: best bet = 60%+ chance, price no worse than -300).

1. **Props, not sides.** The game model never beat the closing spread over 8 seasons ([[Game Model Backtest]]). Lockd's edge has to come from player props, where usage data is very predictable ([[What Sticks Week to Week]]).
2. **Use the 70% floor as the alt-line filter.** If a book's alt line is at or below a player's floor, Lockd's chance should be about 70%. Break-even for a 70% bet is about **-233**. So an alt line at the floor priced -233 or better (for example -200) is value; -300 needs about 75%. ([[Week {WK} Floor Lines]], [[Prop Model Backtest]])
3. **Build parlays from connected legs.** Pair a QB with his WR1, or an RB1 with his team winning. Don't pair WR1 + WR2 ([[Same-Game Connections]]).
4. **Discount TDs.** Raw TD chances run hot; calibrate them ([[Prop Model Backtest]]).
5. **Weather and primetime unders are the only totals trends worth a flag** ([[Market Tendencies]]).
6. **Usage first, matchup second.** Matchup factors move projections only a few percent; a role change ([[Usage Risers and Fallers]]) moves them a lot.
7. **Re-check injuries Friday.** This vault uses the early-week report ([[Week {WK} Injury Watch]]).
""")
node("model:lessons", "model", "Lessons for Lockd", "What the data says about Lockd's rules.", size=2.0, note="Lessons for Lockd")
edge("hub:home", "model:lessons", "has model")
for x in ["model:game", "model:prop", "trend:corr", "trend:market", "trend:usage", "trend:stick"]:
    edge("model:lessons", x, "learns from")

# Data sources
files = sorted(os.listdir(DATA))
hist = sorted({re.sub(r"_\d{4}.*", "", f) for f in os.listdir(f"{DATA}/history")})
write("Data/Data Sources.md", fm(type="data") + f"""# Data Sources

Everything comes from the public GitHub repo **LockdPicks/lockd-data** (nflverse files), last updated **{upd}**.

## Current-season files
{chr(10).join('- `' + f + '`' for f in files if f != 'history')}

## History folder (many seasons each)
{chr(10).join('- `' + f + '`' for f in hist)}

## Used for this vault
- Games, lines, results: `games.csv`
- Team EPA and stats: `stats_team_week_*`
- Player stats: `stats_player_week_*` ({S - 4}-{S})
- Snap share: `snap_counts_*`
- Injuries: `injuries_{S}.csv` (week {WK}); roster status: `roster_weekly_{S}.csv`
""")
node("data:src", "data", "Data Sources", "lockd-data GitHub repo files.", size=1.4, note="Data Sources")
edge("hub:home", "data:src", "built from")

# ---------- game notes ----------
week_rows = []
for x in games_info:
    g, a, h = x["g"], x["a"], x["h"]
    gid = f"game:{g.game_id}"
    tags = []
    if g.total_line >= 47: tags.append("Shootout")
    if g.div_game == 1: tags.append("Divisional Games")
    if abs(g.spread_line) >= 7: tags.append("Big Favorites")
    if int(str(g.gametime)[:2]) >= 19: tags.append("Primetime Unders")
    gp = props[props.game_id == g.game_id]
    # QB-WR stacks
    stacks = []
    for tm in (a, h):
        q = gp[(gp.team == tm) & (gp.position == "QB") & (gp.stat == "passing_yards")].sort_values("projection", ascending=False).head(1)
        w = gp[(gp.team == tm) & (gp.position.isin(["WR", "TE"])) & (gp.stat == "receiving_yards")].sort_values("target_share", ascending=False).head(1)
        if len(q) and len(w):
            stacks.append((q.iloc[0], w.iloc[0]))
    fl = core[core.game_id == g.game_id].groupby("player").head(1).head(6)
    tdp = gp[(gp.stat == "tds")].sort_values("td_prob", ascending=False).head(4)
    lean = x["lean"]
    lean_txt = (f"Model leans **{h if lean > 0 else a}** against the spread by {abs(lean):.1f} pts (small; the spread model hasn't beaten the market, so treat as a lean, not a bet)."
                if abs(lean) >= 0.5 else "Model agrees with the spread. No side lean.")
    tot_lean = g.blend_total - g.total_line
    tot_txt = (f"Leans **{'over' if tot_lean > 0 else 'under'}** by {abs(tot_lean):.1f} pts ({pct(g.over_prob if tot_lean > 0 else 1 - g.over_prob)} chance)."
               if abs(tot_lean) >= 0.75 else "No total lean.")
    if "Primetime Unders" in tags:
        tot_txt += f" Primetime games have gone under {P(1 - PRIME['rate'])} historically."
    ra, rh = rat.loc[a], rat.loc[h]
    def side(t):
        r = rat.loc[t]; s = ats.loc[t]
        return (f"| {tl(t)} | {int(r['rank'])} | {int(r.w)}-{int(r.l)} | {int(r.off_epa_rank)} | {int(r.def_epa_rank)} | {int(r.pass_rate_rank)} | {int(r.plays_pg_rank)} | {s.ats_w}-{s.ats_l}-{s.ats_p} | {s.over}-{s.under} |")
    # matchup notes: biggest edges by position
    mnotes = []
    for off, dfn in ((a, h), (h, a)):
        for pos, st in [("QB", "passing_yards"), ("RB", "rushing_yards"), ("WR", "receiving_yards"), ("TE", "receiving_yards")]:
            f = dvp[(dvp.team == dfn) & (dvp.position == pos)]
            if len(f):
                fv = f.iloc[0][f"dfac_{st}"]
                if fv >= 1.10: mnotes.append(f"- {tl(off)} {pos}s get a **plus matchup**: {tl(dfn)} allows {pct(fv - 1)} more {STATLBL[st].lower()} to {pos}s than average.")
                if fv <= 0.88: mnotes.append(f"- {tl(off)} {pos}s face a **tough matchup**: {tl(dfn)} allows {pct(1 - fv)} fewer {STATLBL[st].lower()} to {pos}s.")
        for lab, con in team_tags[dfn]:
            if con in ("Pass Funnel Defense", "Run Funnel Defense"):
                mnotes.append(f"- {tl(dfn)} is a {cl(con, lab.lower())}: expect {tl(off)} to {'throw' if 'Pass' in con else 'run'} more.")
    injl = [f"- {pl(r.full_name)} ({r.team} {r.position}): {inj_txt(r.full_name, r.team)}" for r in inj[inj.team.isin([a, h])].itertuples()
            if inj_txt(r.full_name, r.team) and "Rest day" not in inj_txt(r.full_name, r.team) and r.position in ("QB", "RB", "WR", "TE")]
    played_note = "\n> [!note] This game was played {g.gameday}, after the data snapshot. Prediction shown as made before kickoff.\n" if x["played"] else ""
    body = fm(type="game", week=WK, tags=["game"] + [t.replace(" ", "-").lower() for t in tags]) + f"""# {a} at {h}: {x['g'].gameday} {g.gametime} ET
{played_note}
{tl(a)} at {tl(h)} · {g.roof}{' · divisional' if g.div_game == 1 else ''} · QBs: {pl(g.away_qb_name) if isinstance(g.away_qb_name, str) else '?'} vs {pl(g.home_qb_name) if isinstance(g.home_qb_name, str) else '?'}

## Prediction
| | {a} | {h} |
|---|---|---|
| Projected score | **{g.proj_away:.1f}** | **{g.proj_home:.1f}** |
| Market implied | {g.implied_away:.1f} | {g.implied_home:.1f} |
| Win chance | {pct(1 - g.home_win_prob)} | {pct(g.home_win_prob)} |

- **Pick to win:** {tl(x['fav'])} ({pct(x['win_p'])})
- **Spread:** {h} {(-g.spread_line):+.1f}. {lean_txt}
- **Total:** {g.total_line} (projected {g.blend_total:.1f}). {tot_txt}

## Team comparison
| Team | Power rank | Record | Off EPA rank | Def EPA rank | Pass-rate rank | Pace rank | ATS | O-U |
|---|---|---|---|---|---|---|---|---|
{side(a)}
{side(h)}

## Matchup edges
{chr(10).join(mnotes) if mnotes else '- No standout position matchups.'}

## Safest props (70% floor lines)
| Player | Prop | Floor (~70%) | Projection | Matchup factor | Note |
|---|---|---|---|---|---|
{chr(10).join(f"| {pl(r.player)} | {STATLBL[r.stat]} | {fmt_line(r.floor70, r.stat)} | {r.projection:.1f} | {r.def_factor:.2f} | {r.inj_txt or '-'} |" for r in fl.itertuples()) or '| - | | | | | |'}

## Anytime TD chances (calibrated)
{chr(10).join(f"- {pl(r.player)} ({r.team} {r.position}): {pct(r.td_prob)}" for r in tdp.itertuples())}

## Parlay connections
{chr(10).join(f"- {cl('QB-WR Stack')}: {pl(q.player)} pass yds (proj {q.projection:.0f}) + {pl(w.player)} rec yds (proj {w.projection:.0f}). Linked at r = {R_STACK:+.2f}." for q, w in stacks)}

## Injury watch (skill players, early week)
{chr(10).join(injl) if injl else '- None listed.'}

Ideas: {", ".join(cl(t) for t in tags) or '-'} · Back to [[Week {WK} Predictions]]
"""
    write(f"Week {WK}/Games/{gname(a, h)}.md", body)
    node(gid, "game", f"{a} @ {h}", f"Pick: {x['fav']} {pct(x['win_p'])}. Proj {a} {g.proj_away:.0f} - {h} {g.proj_home:.0f}. Total {g.total_line}, proj {g.blend_total:.1f}.",
         size=1.8, note=gname(a, h))
    edge(gid, f"team:{a}", "away"); edge(gid, f"team:{h}", "home")
    for t in tags:
        edge(gid, f"c:{t}", "situation")
    for q, w in stacks:
        edge(f"pl:{q.player}", f"pl:{w.player}", "stack", f"QB-WR stack r={R_STACK:+.2f}")
        edge(f"pl:{q.player}", "c:QB-WR Stack", "stack QB")
        edge(f"pl:{w.player}", "c:QB-WR Stack", "stack receiver")
    week_rows.append(f"| {gl(a, h)} | {g.gameday[5:]} {g.gametime} | **{x['fav']}** {pct(x['win_p'])} | {a} {g.proj_away:.0f} - {h} {g.proj_home:.0f} | {h} {(-g.spread_line):+.1f} | {(h if lean > 0 else a) + ' ' + format(abs(lean), '.1f') if abs(lean) >= 0.5 else '-'} | {g.total_line} | {('O' if tot_lean > 0 else 'U') + ' ' + format(abs(tot_lean), '.1f') if abs(tot_lean) >= 0.75 else '-'} |")

write(f"Week {WK}/Week {WK} Predictions.md", fm(type="predictions", week=WK) + f"""# Week {WK} Predictions

Projected scores blend the closing line with the stats model ([[How Predictions Are Made]]). Leans are small on purpose: the market is hard to beat on sides and totals ([[Game Model Backtest]]).

| Game | Date/time ET | Pick to win | Projected score | Spread | Spread lean | Total | Total lean |
|---|---|---|---|---|---|---|---|
{chr(10).join(week_rows)}

## Where to look for real edges
- [[Week {WK} Floor Lines]]: props with ~70% hit rates out of sample
- [[Same-Game Connections]]: build parlays from linked legs
- [[Week {WK} Injury Watch]]
""")
node("hub:week", "hub", f"Week {WK} Predictions", f"All week {WK} games.", size=2.4, note=f"Week {WK} Predictions")
edge("hub:home", "hub:week", "this week")
for x in games_info:
    edge("hub:week", f"game:{x['g'].game_id}", "game")

# floors note
rows = "\n".join(f"| {i + 1} | {pl(r.player)} | {r.position} | {r.team} vs {r.opponent} | {STATLBL[r.stat]} | **{fmt_line(r.floor70, r.stat)}** | {r.projection:.1f} | {r.def_factor:.2f} | {r.env:.2f} | {pct(r.snap_pct) if pd.notna(r.snap_pct) else '-'} | {r.inj_txt or '-'} |"
                 for i, r in enumerate(best_floors.itertuples()))
allf = props[props.stat != "tds"].sort_values(["team", "player"])
write(f"Week {WK}/Week {WK} Floor Lines.md", fm(type="props", week=WK) + f"""# Week {WK} Floor Lines

A **floor line** is the number a player cleared about 70% of the time when this method was tested on {LAST} ([[Prop Model Backtest]], {cl("Floor Lines")}). Ranked by matchup, game environment and snap share. Players with Out/Doubtful/DNP tags are left off.

**How to use with sportsbooks:** find an alt line at or below the floor. At ~70%, anything priced better than **-233** is value.

| # | Player | Pos | Game | Prop | 70% floor | Projection | Matchup | Environment | Snap % | Injury |
|---|---|---|---|---|---|---|---|---|---|---|
{rows}

## Every projection
See each player's note, or the table below (floor ~70%, ceiling ~20% chance to go over).

| Player | Team | Opp | Prop | Floor | Projection | Ceiling |
|---|---|---|---|---|---|---|
{chr(10).join(f"| {pl(r.player)} | {r.team} | {r.opponent} | {STATLBL[r.stat]} | {fmt_line(r.floor70, r.stat)} | {r.projection:.1f} | {r.ceiling80:.1f} |" for r in allf.itertuples())}
""")
node("hub:floors", "hub", f"Week {WK} Floor Lines", "Props cleared ~70% in testing.", size=2.2, note=f"Week {WK} Floor Lines")
edge("hub:home", "hub:floors", "this week"); edge("hub:floors", "c:Floor Lines", "uses"); edge("hub:floors", "model:prop", "tested by")
for r in best_floors.itertuples():
    edge("hub:floors", f"pl:{r.player}", "safe floor", f"{STATLBL[r.stat]} {fmt_line(r.floor70, r.stat)}")

# injury note
ij = inj[inj.position.isin(["QB", "RB", "WR", "TE"])].copy()
ij["txt"] = [inj_txt(n, t) for n, t in zip(ij.full_name, ij.team)]
ij = ij[ij.txt != ""]
write(f"Week {WK}/Week {WK} Injury Watch.md", fm(type="injuries", week=WK) + f"""# Week {WK} Injury Watch (skill players)

From `injuries_{S}.csv`, early-week practice reports. Re-check the final Friday report before locking picks ({cl("Injuries")}).

| Player | Team | Pos | Status |
|---|---|---|---|
{chr(10).join(f"| {pl(r.full_name)} | {tl(r.team)} | {r.position} | {r.txt} |" for r in ij.sort_values(['team', 'position']).itertuples())}
""")
node("hub:inj", "hub", f"Week {WK} Injury Watch", "Practice report.", size=1.4, note=f"Week {WK} Injury Watch")
edge("hub:week", "hub:inj", "check"); edge("hub:inj", "c:Injuries", "uses")

# ---------- player notes ----------
pp = props.copy()
players = sorted(set(pp.player) | risers | fallers)
pinfo = {}
for name in players:
    d = pp[pp.player == name]
    u = use[use.player == name]
    team = d.team.iloc[0] if len(d) else u.team.iloc[0]
    pos = d.position.iloc[0] if len(d) else u.position.iloc[0]
    opp = d.opponent.iloc[0] if len(d) else None
    gi = next((x for x in games_info if team in (x["a"], x["h"])), None)
    lines = []
    for r in d.itertuples():
        if r.stat == "tds":
            lines.append(f"| Anytime TD | {pct(r.td_prob)} chance | | | |")
        else:
            lines.append(f"| {STATLBL[r.stat]} | {r.projection:.1f} | {fmt_line(r.floor70, r.stat)} | {r.ceiling80:.1f} | {r.recent_avg:.1f} |")
    tags = []
    if name in risers: tags.append("usage riser")
    if name in fallers: tags.append("usage faller")
    mainr = d[d.stat == MAIN[pos]]
    dfac = mainr.def_factor.iloc[0] if len(mainr) else 1
    if dfac >= 1.12: tags.append("plus matchup")
    if dfac <= 0.88: tags.append("tough matchup")
    useline = ""
    if len(u):
        r = u.iloc[0]
        useline = (f"| Snap share | {pct(r.offense_pct_season)} | {pct(r.offense_pct_l3)} |\n| Target share | {pct(r.target_share_season)} | {pct(r.target_share_l3)} |\n"
                   f"| Carry share | {pct(r.carry_share_season)} | {pct(r.carry_share_l3)} |\n| PPR points | {r.fantasy_points_ppr_season:.1f} | {r.fantasy_points_ppr_l3:.1f} |")
    injt = d.inj_txt.iloc[0] if len(d) else inj_txt(name, team)
    body = fm(type="player", position=pos, team=team, aliases=[name] if safe(name) != name else [], tags=["player", pos.lower()] + [t.replace(" ", "-") for t in tags]) + f"""# {name}
{pos} · {tl(team)}{' · Week ' + str(WK) + ': ' + gl(gi['a'], gi['h']) if gi else ''}{' · vs ' + tl(opp) if opp else ''}
{('> [!warning] Injury: ' + injt) if injt else ''}

## Week {WK} projections
| Prop | Projection | 70% floor | 20% ceiling | Recent weighted avg |
|---|---|---|---|---|
{chr(10).join(lines) if lines else '| Not projected this week (role too small or injured) | | | | |'}

Matchup factor on {STATLBL[MAIN[pos]].lower()}: **{dfac:.2f}** ({'plus' if dfac >= 1.1 else 'tough' if dfac <= 0.9 else 'neutral'}). See [[Defense vs Position]].

## Usage ({S})
| | Season | Last 3 |
|---|---|---|
{useline or '| - | - | - |'}

Tags: {', '.join(tags) or '-'} · Ideas: {cl('Snap Share')}, {cl('Target Share') if pos in ('WR', 'TE') else cl('Carry Share') if pos == 'RB' else cl('EPA per Play')}{', ' + cl('Usage Trend') if tags and 'usage' in tags[0] else ''}
"""
    write(f"Players/{safe(name)}.md", body)
    mp = d[d.stat == MAIN[pos]]
    summ = (f"{pos} {team}. Wk{WK} {STATLBL[MAIN[pos]]}: proj {mp.projection.iloc[0]:.0f}, floor {mp.floor70.iloc[0]:.0f}." if len(mp) else f"{pos} {team}.")
    if injt: summ += f" Injury: {injt}."
    node(f"pl:{name}", "player", name, summ, group=pos, size=0.9 + (0.6 if name in set(best_floors.player) else 0), note=safe(name))
    edge(f"pl:{name}", f"team:{team}", "plays for")
    if name in risers: edge(f"pl:{name}", "c:Usage Trend", "rising role")
    if name in fallers: edge(f"pl:{name}", "c:Usage Trend", "falling role")
    if dfac >= 1.12 and opp: edge(f"pl:{name}", f"team:{opp}", "plus matchup", f"factor {dfac:.2f}")
    if dfac <= 0.88 and opp: edge(f"pl:{name}", f"team:{opp}", "tough matchup", f"factor {dfac:.2f}")
    if injt and risky(injt): edge(f"pl:{name}", "c:Injuries", "injury flag")

# ---------- team notes ----------
for t in TEAM:
    r, a = rat.loc[t], ats.loc[t]
    gi = next((x for x in games_info if t in (x["a"], x["h"])), None)
    opp = (gi["h"] if gi["a"] == t else gi["a"]) if gi else None
    tplayers = sorted(set(pp[pp.team == t].player) | set(u for u in risers | fallers if use[use.player == u].team.iloc[0] == t))
    dvt = dvp[dvp.team == t].set_index("position")
    dvrows = "\n".join(f"| {pos} | {dvt.loc[pos, f'allowed_{st}']:.1f} {STATLBL[st].lower()} | {dvt.loc[pos, f'dfac_{st}']:.2f} |" for pos, st in
                       [("QB", "passing_yards"), ("RB", "rushing_yards"), ("WR", "receiving_yards"), ("TE", "receiving_yards")] if pos in dvt.index)
    body = fm(type="team", team=t, tags=["team"] + [x[0].replace(" ", "-").replace("(", "").replace(")", "").lower() for x in team_tags[t]]) + f"""# {t} {TEAM[t]}

**{int(r.w)}-{int(r.l)}{'-' + str(int(r.t)) if r.t else ''}** · Power rank **{int(r['rank'])}** (rating {sgn(r.rating)}) · Week {WK}: {gl(gi['a'], gi['h']) + ' vs ' + tl(opp) if gi else 'bye'}

## Profile
| | Value | Rank |
|---|---|---|
| Offense EPA/play (adj.) | {r.off_epa:+.3f} | {int(r.off_epa_rank)} |
| Defense EPA/play allowed (adj., + = better) | {r.def_epa:+.3f} | {int(r.def_epa_rank)} |
| Pass EPA/dropback | {r.pass_epa_pp:+.3f} | |
| Rush EPA/carry | {r.rush_epa_pp:+.3f} | |
| Pass rate | {pct(r.pass_rate)} | {int(r.pass_rate_rank)} |
| Plays per game | {r.plays_pg:.1f} | {int(r.plays_pg_rank)} |
| Points for / against per game | {r.pf_pg:.1f} / {r.pa_pg:.1f} | |
| Last 3 games avg margin | {sgn(r.last3_margin)} | |

## Betting
ATS {a.ats_w}-{a.ats_l}-{a.ats_p} (as favorite {a.fav_ats}, as underdog {a.dog_ats}) · Over/under {a.over}-{a.under}-{a.ou_push} · Avg vs total {sgn(a.avg_ou)}

## Defense vs position
| Position | Allowed per game | Matchup factor |
|---|---|---|
{dvrows}

## Tags
{chr(10).join(f"- {lab} → {cl(con)}" for lab, con in team_tags[t]) or '- none'}

## Players
{", ".join(pl(p) for p in tplayers) or '-'}

Back to [[Power Ratings]] · [[Betting Records {S}]]
"""
    write(f"Teams/{tn(t)}.md", body)
    node(f"team:{t}", "team", f"{t} {TEAM[t]}", f"{int(r.w)}-{int(r.l)}, power rank {int(r['rank'])}. Off EPA rank {int(r.off_epa_rank)}, def {int(r.def_epa_rank)}. ATS {a.ats_w}-{a.ats_l}.",
         size=1.4 + max(0, (16 - r['rank'])) / 16, note=tn(t))
    edge("trend:power", f"team:{t}", "rates")
    for lab, con in team_tags[t]:
        edge(f"team:{t}", f"tag:{lab}", "tagged")

# 3D map note
write("Lockd 3D Map.md", fm(type="map") + """# Lockd 3D Map

An interactive 3D map of every team, player, game, trend and idea in this vault, with the connections between them.

- Open `Lockd 3D Map.html` (in this vault folder) in your browser, or use the online version linked in the chat.
- Drag to spin, scroll to zoom, click any ball to see its details and connections.
- Colors: teams, players (by position), games, trends, ideas and models.

Back to [[Home]]
""")

# Obsidian graph colors
os.makedirs(f"{V}/.obsidian", exist_ok=True)
json.dump({"colorGroups": [
    {"query": "path:Teams", "color": {"a": 1, "rgb": 0x3B82F6}},
    {"query": "path:Players", "color": {"a": 1, "rgb": 0x22C55E}},
    {"query": f'path:"Week {WK}"', "color": {"a": 1, "rgb": 0xF59E0B}},
    {"query": "path:Trends", "color": {"a": 1, "rgb": 0xEC4899}},
    {"query": "path:Concepts", "color": {"a": 1, "rgb": 0xA855F7}},
    {"query": "path:Models", "color": {"a": 1, "rgb": 0xEF4444}}],
    "showTags": False, "showArrow": False, "lineSizeMultiplier": 1, "nodeSizeMultiplier": 1.1,
    "centerStrength": 0.5, "repelStrength": 12, "linkStrength": 1, "linkDistance": 220}, open(f"{V}/.obsidian/graph.json", "w"), indent=1)

# stub notes for linked people without a note
import collections
names = {os.path.splitext(f)[0] for _, _, fs in os.walk(V) for f in fs if f.endswith(".md")}
links = collections.defaultdict(set)
for d, _, fs in os.walk(V):
    for f in fs:
        if f.endswith(".md"):
            for l in re.findall(r"\[\[([^\]|#]+)", open(os.path.join(d, f), encoding="utf-8").read()):
                if l not in names:
                    links[l].add(os.path.splitext(f)[0])
pl_all = pd.read_csv(f"{DATA}/players.csv", low_memory=False, usecols=["display_name", "position", "latest_team", "status"])
for l, srcs in links.items():
    i = inj[inj.full_name.apply(safe) == l]
    q = up[(up.home_qb_name.fillna("").apply(safe) == l) | (up.away_qb_name.fillna("").apply(safe) == l)]
    pr = pl_all[pl_all.display_name.apply(safe) == l]
    team = i.team.iloc[0] if len(i) else (pr.latest_team.iloc[0] if len(pr) else "")
    team = {"LAR": "LA"}.get(team, team)
    pos = i.position.iloc[0] if len(i) else (pr.position.iloc[0] if len(pr) else "")
    real = i.full_name.iloc[0] if len(i) else (pr.display_name.iloc[0] if len(pr) else l)
    it = inj_txt(real, team) if team else ""
    body = fm(type="player", position=pos, team=team, aliases=[real] if real != l else [], tags=["player", "stub"]) + f"""# {real}
{pos}{' · ' + tl(team) if team in TEAM else ''}
{('> [!warning] Injury: ' + it) if it else ''}

Not projected for week {WK} (role too small, injured, or a backup/starting QB without enough attempts this season).

Mentioned in: {", ".join("[[" + x + "]]" for x in sorted(srcs))}
"""
    write(f"Players/{l}.md", body)
    if team in TEAM:
        node(f"pl:{real}", "player", real, f"{pos} {team}. Not projected." + (f" Injury: {it}." if it else ""), group=pos if pos in ("QB","RB","WR","TE") else "other", size=0.6, note=l)
        edge(f"pl:{real}", f"team:{team}", "plays for")
        if it and risky(it): edge(f"pl:{real}", "c:Injuries", "injury flag")

# drop edges to missing nodes
E = [e for e in edges if e["source"] in nodes and e["target"] in nodes]
missing = [e for e in edges if not (e["source"] in nodes and e["target"] in nodes)]
json.dump(dict(nodes=list(nodes.values()), links=E, week=WK, updated=upd), open(f"{OUT}/graph.json", "w"))
print("nodes", len(nodes), "edges", len(E), "missing", len(missing), missing[:5])
print(sum(len(f) for _, _, f in os.walk(V)), "files")
