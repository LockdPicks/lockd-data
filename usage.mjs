// Lockd usage data job. Runs on GitHub every morning (see .github/workflows/usage.yml).
// Downloads free nflverse data, works out each player's snap %, target share, carry share and
// red-zone touches, and sends the small result to Lockd. Needs two GitHub secrets: LOCKD_URL and LOCKD_KEY.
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
  p.weeks.set(wk, { tgt: num(r.target_share), car: num(r.carries) || 0, rz: 0, snap: null });
  const tk = `${team}|${wk}`; const t = teamWeek.get(tk) || teamWeek.set(tk, { carries: 0, rzOpp: 0 }).get(tk);
  t.carries += num(r.carries) || 0;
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
  const tk = `${r.posteam}|${wk}`; const t = teamWeek.get(tk) || teamWeek.set(tk, { carries: 0, rzOpp: 0 }).get(tk); t.rzOpp++;
  const p = id && players.get(id); if (!p) return;
  const w = p.weeks.get(wk) || { tgt: null, car: 0, rz: 0, snap: null }; w.rz++; p.weeks.set(wk, w); rzPlays++;
};
try { await first(pbpTries); } catch (e) { console.log('Play-by-play not available:', e.message); }
console.log('red-zone touches counted:', rzPlays);

// 4. Summaries: season and last 3 games
const avg = (a) => { const v = a.filter((x) => x != null); return v.length ? Math.round((v.reduce((s, x) => s + x, 0) / v.length) * 1000) / 1000 : null; };
const out = [];
for (const p of players.values()) {
  if (!['QB', 'RB', 'WR', 'TE', 'FB'].includes(p.pos)) continue;
  const wks = [...p.weeks.entries()].sort((a, b) => a[0] - b[0]);
  const row = (wk, w) => ({ ...w, carShare: (() => { const t = teamWeek.get(`${p.team}|${wk}`); return t && t.carries ? w.car / t.carries : null; })(), rzShare: (() => { const t = teamWeek.get(`${p.team}|${wk}`); return t && t.rzOpp ? w.rz / t.rzOpp : null; })() });
  const all = wks.map(([wk, w]) => row(wk, w)), l3 = all.slice(-3);
  out.push({ key: nameKey(p.name), name: p.name, team: p.team, pos: p.pos, g: all.length,
    snapS: avg(all.map((w) => w.snap)), snap3: avg(l3.map((w) => w.snap)), tgtS: avg(all.map((w) => w.tgt)), tgt3: avg(l3.map((w) => w.tgt)),
    carS: avg(all.map((w) => w.carShare)), car3: avg(l3.map((w) => w.carShare)), rzS: avg(all.map((w) => w.rz)), rz3: avg(l3.map((w) => w.rz)), rzShareS: avg(all.map((w) => w.rzShare)) });
}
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
