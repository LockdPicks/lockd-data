// Lockd usage data job. Runs on GitHub every morning (see .github/workflows/usage.yml).
// Downloads free nflverse data, works out each player's snap %, target share, carry share and
// red-zone touches, projects his targets, carries and pass attempts for the next game, and sends the small result to Lockd. Needs two GitHub secrets: LOCKD_URL and LOCKD_KEY.
import { createGunzip } from 'node:zlib';
import { Readable } from 'node:stream';
import { createInterface } from 'node:readline';

const now = new Date();
const SEASON = Number(process.env.SEASON) || (now.getUTCMonth() < 2 ? now.getUTCFullYear() - 1 : now.getUTCFullYear());
const BASE = process.env.NFLVERSE_BASE || 'https://github.com/nflverse/nflverse-data/releases/download';
const nameKey = (n) => String(n || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toUpperCase().replace(/\b(JR|SR|II|III|IV|V)\b\.?/g, '').replace(/[^A-Z]/g, '');

function splitLine(line) {
  const out = []; let cur = '', q = false;
  for (let i = 0; i < line.length; i++) {
    const ch = line[i];
    if (q) { if (ch === '"') { if (line[i + 1] === '"') { cur += '"'; i++; } else q = false; } else cur += ch; }
    else if (ch === '"') q = true; else if (ch === ',') { out.push(cur); cur = ''; } else cur += ch;
  }
  out.push(cur); return out;
}
// Reads a CSV (optionally .gz) line by line, calling onRow(object) for each row
async function readCsv(url, onRow) {
  const res = await fetch(url);
  if (!res.ok) throw new Error(`${res.status} for ${url}`);
  let stream = Readable.fromWeb(res.body);
  if (url.endsWith('.gz')) stream = stream.pipe(createGunzip());
  const rl = createInterface({ input: stream, crlfDelay: Infinity });
  let head = null, buf = '';
  for await (const line of rl) {
    buf = buf ? `${buf}\n${line}` : line;
    if ((buf.match(/"/g) || []).length % 2) continue; // a quoted field runs onto the next line
    const cells = splitLine(buf); buf = '';
    if (!head) { head = cells; continue; }
    const row = {}; head.forEach((h, i) => { row[h] = cells[i]; }); onRow(row);
  }
  return head;
}
const first = async (tries) => { // try file names in order (nflverse has renamed some files)
  for (const [tag, file] of tries) { try { return await readCsv(`${BASE}/${tag}/${file}`, tries.onRow); } catch (e) { console.log('skip', file, e.message); } }
  throw new Error(`None of these files were found: ${tries.map((t) => t[1]).join(', ')}`);
};
const num = (x) => (x === undefined || x === '' || x === 'NA' ? null : Number(x));

// 1. Weekly player stats: targets, carries, target share
const players = new Map(); // gsis id -> { name, team, pos, weeks: Map(week -> {...}) }
const teamWeek = new Map(); // team|week -> { carries, rzOpp }
const statsTries = [['stats_player', `stats_player_week_${SEASON}.csv`], ['player_stats', `player_stats_${SEASON}.csv`]];
statsTries.onRow = (r) => {
  if ((r.season_type || 'REG') !== 'REG') return;
  const id = r.player_id, wk = num(r.week); if (!id || !wk) return;
  const team = r.team || r.recent_team;
  const p = players.get(id) || players.set(id, { name: r.player_display_name || r.player_name, team, pos: r.position, weeks: new Map() }).get(id);
  p.team = team;
  const n0 = (x) => num(x) || 0;
  p.weeks.set(wk, { tgt: num(r.target_share), car: n0(r.carries), rz: 0, rzc: 0, rzt: 0, snap: null, T: n0(r.targets), R: n0(r.receptions), RY: n0(r.receiving_yards), C: n0(r.carries), CY: n0(r.rushing_yards), A: n0(r.attempts), CP: n0(r.completions), PY: n0(r.passing_yards), PT: n0(r.passing_tds), IN: n0(r.passing_interceptions ?? r.interceptions), TD: n0(r.rushing_tds) + n0(r.receiving_tds) + n0(r.special_teams_tds), tm: team });
  const tk = `${team}|${wk}`; const t = teamWeek.get(tk) || teamWeek.set(tk, { carries: 0, rzOpp: 0, T: 0, A: 0 }).get(tk);
  t.carries += n0(r.carries); t.T += n0(r.targets); t.A += n0(r.attempts);
};
await first(statsTries);
console.log('players with stats:', players.size);

// 2. Snap counts (matched by name + team)
const byName = new Map([...players.entries()].map(([id, p]) => [`${nameKey(p.name)}|${p.team}`, id]));
const snapTries = [['snap_counts', `snap_counts_${SEASON}.csv`]];
let snapRows = 0;
snapTries.onRow = (r) => {
  if ((r.game_type || 'REG') !== 'REG') return;
  const id = byName.get(`${nameKey(r.player)}|${r.team}`); const wk = num(r.week); if (!id || !wk) return;
  let pct = num(r.offense_pct); if (pct == null) return; if (pct > 1) pct /= 100;
  const w = players.get(id).weeks.get(wk) || { tgt: null, car: 0, rz: 0, snap: null };
  w.snap = pct; players.get(id).weeks.set(wk, w); snapRows++;
};
try { await first(snapTries); } catch (e) { console.log('Snap counts not available:', e.message); }
console.log('snap rows matched:', snapRows);

// 3. Red-zone touches from play-by-play: targets + carries inside the opponent's 20
const pbpTries = [['pbp', `play_by_play_${SEASON}.csv.gz`]];
let rzPlays = 0;
pbpTries.onRow = (r) => {
  if ((r.season_type || 'REG') !== 'REG' || (r.play_type !== 'run' && r.play_type !== 'pass')) return;
  const yl = num(r.yardline_100), wk = num(r.week); if (yl == null || yl > 20 || !wk) return;
  const id = r.play_type === 'run' ? r.rusher_player_id : r.receiver_player_id;
  const tk = `${r.posteam}|${wk}`; const t = teamWeek.get(tk) || teamWeek.set(tk, { carries: 0, rzOpp: 0, T: 0, A: 0 }).get(tk); t.rzOpp++;
  const p = id && players.get(id); if (!p) return;
  const w = p.weeks.get(wk) || { tgt: null, car: 0, rz: 0, snap: null }; w.rz++; if (r.play_type === 'run') w.rzc = (w.rzc || 0) + 1; else w.rzt = (w.rzt || 0) + 1; p.weeks.set(wk, w); rzPlays++;
};
try { await first(pbpTries); } catch (e) { console.log('Play-by-play not available:', e.message); }
console.log('red-zone touches counted:', rzPlays);

// 4. Summaries: season and last 3 games
const avg = (a) => { const v = a.filter((x) => x != null); return v.length ? Math.round((v.reduce((s, x) => s + x, 0) / v.length) * 1000) / 1000 : null; };
// Next-game projection inputs. Opportunities: his share of the team's plays, each older game counting 13% less.
// Efficiency: season totals pulled hard toward the average for his position (100 targets, 200 carries or 400 passes' worth).
// These settings were fitted on 2021-2024 games and checked on 2025-2026.
let UPTO = Infinity; // only use weeks before this one (backtest)
const DECAY = 0.87, TEAM = { T: 31, carries: 26.5, A: 33 };
const YPT = { WR: 7.9, TE: 7.2, RB: 5.8, FB: 5.8, QB: 6 }, CR = { WR: 0.63, TE: 0.71, RB: 0.77, FB: 0.77, QB: 0.7 }, YPC = { RB: 4.25, QB: 4.6, WR: 5.5, TE: 3.5, FB: 3 };
const wavg = (xs) => { let s = 0, w = 0; xs.forEach((x, i) => { const k = DECAY ** (xs.length - 1 - i); s += k * x; w += k; }); return w ? s / w : 0; };
const teamAvg = (team, f) => 0.7 * wavg([...teamWeek.entries()].filter(([k]) => k.startsWith(`${team}|`) && +k.split('|')[1] < UPTO).sort((a, b) => a[0].split('|')[1] - b[0].split('|')[1]).map(([, t]) => t[f])) + 0.3 * TEAM[f];
const teamCache = new Map();
const teamProj = (team) => teamCache.get(team) || teamCache.set(team, { T: teamAvg(team, 'T'), carries: teamAvg(team, 'carries'), A: teamAvg(team, 'A') }).get(team);
function nextGame(p, wks) {
  const g = wks.filter(([, w]) => w.snap > 0 || w.T + w.C + w.A > 0).map(([wk, w]) => ({ T: 0, R: 0, RY: 0, C: 0, CY: 0, A: 0, CP: 0, PY: 0, PT: 0, IN: 0, TD: 0, ...w, t: teamWeek.get(`${w.tm || p.team}|${wk}`) || { T: 31, carries: 26.5 } }));
  if (g.length < 4) return {};
  const W = (f) => wavg(g.map(f)), S = (k) => g.reduce((s, w) => s + (w[k] || 0), 0), t = teamProj(p.team), r = (x, d = 3) => Math.round(x * 10 ** d) / 10 ** d;
  const eff = (num1, den, prior, k) => r((S(num1) + k * prior) / (S(den) + k), 4);
  return {
    eT: r((W((w) => w.T) / Math.max(W((w) => w.t.T), 0.1)) * t.T, 2), eC: r((W((w) => w.C) / Math.max(W((w) => w.t.carries), 0.1)) * t.carries, 2), eA: p.pos === 'QB' ? r(0.75 * W((w) => w.A) + 0.25 * t.A, 2) : 0,
    ypt: eff('RY', 'T', YPT[p.pos], 100), cr: eff('R', 'T', CR[p.pos], 100), ypc: eff('CY', 'C', YPC[p.pos], 200),
    ypa: eff('PY', 'A', 7.1, 400), cp: eff('CP', 'A', 0.65, 400), tdr: eff('PT', 'A', 0.044, 400), ir: eff('IN', 'A', 0.023, 400),
    rzc: r(W((w) => w.rzc || 0), 2), rzt: r(W((w) => w.rzt || 0), 2), tdg: r(W((w) => w.TD), 3),
  };
}
function summarizePlayers(upto = Infinity) {
UPTO = upto; teamCache.clear();
const out = [];
for (const p of players.values()) {
  if (!['QB', 'RB', 'WR', 'TE', 'FB'].includes(p.pos)) continue;
  const wks = [...p.weeks.entries()].filter(([wk]) => wk < upto).sort((a, b) => a[0] - b[0]);
  if (!wks.length) continue;
  const row = (wk, w) => ({ ...w, carShare: (() => { const t = teamWeek.get(`${p.team}|${wk}`); return t && t.carries ? w.car / t.carries : null; })(), rzShare: (() => { const t = teamWeek.get(`${p.team}|${wk}`); return t && t.rzOpp ? w.rz / t.rzOpp : null; })() });
  const all = wks.map(([wk, w]) => row(wk, w)), l3 = all.slice(-3);
  out.push({ key: nameKey(p.name), name: p.name, team: p.team, pos: p.pos, g: all.length,
    snapS: avg(all.map((w) => w.snap)), snap3: avg(l3.map((w) => w.snap)), tgtS: avg(all.map((w) => w.tgt)), tgt3: avg(l3.map((w) => w.tgt)),
    carS: avg(all.map((w) => w.carShare)), car3: avg(l3.map((w) => w.carShare)), rzS: avg(all.map((w) => w.rz)), rz3: avg(l3.map((w) => w.rz)), rzShareS: avg(all.map((w) => w.rzShare)), ...nextGame(p, wks) });
}
return out;
}
// Backtest mode (OUT_DIR set by backtest/run.mjs): save what was known before each week, and send nothing to Lockd
if (process.env.OUT_DIR) {
  const { writeFileSync } = await import('node:fs');
  const last = Math.max(...[...players.values()].flatMap((p) => [...p.weeks.keys()])), byWeek = {};
  for (let wk = 5; wk <= last + 1; wk++) byWeek[wk] = summarizePlayers(wk);
  writeFileSync(`${process.env.OUT_DIR}/usage.json`, JSON.stringify(byWeek));
  console.log(`saved usage for weeks 5-${last + 1}`); process.exit(0);
}
const out = summarizePlayers();
console.log('players summarized:', out.length);
console.log('example:', JSON.stringify(out.find((x) => x.key === 'CEEDEELAMB') || out[0]));

// 5. Send to Lockd in small pieces (Cloudflare's free plan handles small requests best)
const url = process.env.LOCKD_URL, key = process.env.LOCKD_KEY;
if (!url || !key) { console.log('LOCKD_URL or LOCKD_KEY secret missing: nothing sent.'); process.exit(1); }
for (let i = 0; i < out.length; i += 150) {
  const res = await fetch(`${url.replace(/\/$/, '')}/api/usage?key=${encodeURIComponent(key)}`, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ season: SEASON, players: out.slice(i, i + 150) }) });
  console.log(`sent ${Math.min(i + 150, out.length)}/${out.length}:`, res.status, await res.text());
  if (!res.ok) process.exit(1);
}
