import { displayRank, formatStar, MODE_LABELS, modLabel, scoreIdentity } from "./analytics";

const ACCENTS = {
  rose: "#eb6aa7",
  violet: "#9275dc",
  sky: "#4e9ad3",
  mint: "#4da88d",
  peach: "#dc7d5d",
  amber: "#d89b38",
  aqua: "#3aa7a4",
};

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

function safeJson(value) {
  return JSON.stringify(value).replaceAll("<", "\\u003c").replaceAll("&", "\\u0026");
}

function compactScore(score) {
  return {
    key: scoreIdentity(score),
    artist: score.artist || "Unknown artist",
    title: score.title || "Unknown map",
    difficulty: score.difficulty_name || "Unknown difficulty",
    sr: Number(score.star_rating) || 0,
    pp: score.pp == null ? null : Number(score.pp),
    accuracy: score.accuracy == null ? null : Number(score.accuracy) * 100,
    rank: displayRank(score),
    mode: MODE_LABELS[score.ruleset] || score.ruleset || "osu!",
    ruleset: score.ruleset || "osu",
    mods: modLabel(score.mods),
    date: score.ended_at || "",
    beatmapId: score.beatmap_id || null,
    scoreId: score.score_id || null,
    cover: score.cover_url || "",
  };
}

function scoreHref(score) {
  return score.score_id
    ? `https://osu.ppy.sh/scores/${score.ruleset}/${score.score_id}`
    : `https://osu.ppy.sh/beatmaps/${score.beatmap_id}`;
}

function registerGroups(groups, scoreIndex, prefix, items) {
  return (items || []).map((item, index) => {
    const id = `${prefix}-${index}`;
    const seen = new Set();
    groups[id] = [];
    for (const score of item.scores || []) {
      const key = scoreIdentity(score);
      if (!key || seen.has(key)) continue;
      seen.add(key);
      groups[id].push(key);
      if (!scoreIndex[key]) scoreIndex[key] = compactScore(score);
    }
    return { ...item, groupId: id };
  });
}

function distributionHtml(items) {
  const max = Math.max(1, ...items.map((item) => item.count));
  return `<div class="vertical-bars">${items.map((item) => {
    const height = Math.max(4, (item.count / max) * 100);
    return `<button data-group="${item.groupId}" title="${escapeHtml(item.label)} stars: ${item.count} scores">
      <span class="bar-value">${item.count}</span>
      <i style="height:${height}%"></i>
      <small>${escapeHtml(item.label)}</small>
    </button>`;
  }).join("")}</div>`;
}

function horizontalBarsHtml(items, formatter = (value) => value) {
  const max = Math.max(1, ...items.map((item) => item.count));
  return `<div class="horizontal-bars">${items.map((item, index) => `<button data-group="${item.groupId}">
    <span><i class="dot series-${index % 8}"></i>${escapeHtml(item.label)}</span>
    <strong>${escapeHtml(formatter(item.count))}</strong>
    <em><i class="series-bg-${index % 8}" style="width:${Math.max(3, (item.count / max) * 100)}%"></i></em>
  </button>`).join("")}</div>`;
}

function donutHtml(items, centerLabel) {
  const visible = items.filter((item) => item.count > 0);
  const total = visible.reduce((sum, item) => sum + item.count, 0) || 1;
  let offset = 0;
  const circles = visible.map((item, index) => {
    const pct = (item.count / total) * 100;
    const html = `<circle data-group="${item.groupId}" class="donut-segment series-stroke-${index % 8}" cx="60" cy="60" r="44" pathLength="100" stroke-dasharray="${Math.max(0.8, pct - 1)} ${100 - Math.max(0.8, pct - 1)}" stroke-dashoffset="${-offset}"><title>${escapeHtml(item.label)}: ${item.count}</title></circle>`;
    offset += pct;
    return html;
  }).join("");
  return `<div class="donut-layout"><div class="donut"><svg viewBox="0 0 120 120"><circle class="donut-base" cx="60" cy="60" r="44" pathLength="100"/>${circles}</svg><div><strong>${total.toLocaleString()}</strong><span>${escapeHtml(centerLabel)}</span></div></div><div class="donut-legend">${visible.map((item, index) => `<button data-group="${item.groupId}"><i class="dot series-${index % 8}"></i><span>${escapeHtml(item.label)}</span><strong>${item.count}</strong></button>`).join("")}</div></div>`;
}

function monthlyHtml(items) {
  const max = Math.max(1, ...items.map((item) => item.count));
  return `<div class="monthly-bars">${items.map((item, index) => `<button data-group="${item.groupId}" ${item.count ? "" : "disabled"} title="${escapeHtml(item.longLabel)}: ${item.count} scores, ${item.max ? formatStar(item.max) : "-"} peak SR"><span>${item.count}</span><i class="series-bg-${index % 8}" style="height:${Math.max(item.count ? 6 : 1, (item.count / max) * 100)}%"></i><small>${escapeHtml(item.label)}</small><em>${item.max ? `${formatStar(item.max)}★` : ""}</em></button>`).join("")}</div>`;
}

function progressionSvg(records, groups, scoreIndex) {
  if (!records.length) return `<div class="empty">No record progression yet.</div>`;
  const width = 760;
  const height = 250;
  const pad = { left: 42, right: 22, top: 20, bottom: 34 };
  const minTime = records[0].date.getTime();
  const maxTime = records.at(-1).date.getTime();
  const minValue = Math.floor(Math.min(...records.map((item) => item.value)) * 2) / 2 - 0.25;
  const maxValue = Math.ceil(Math.max(...records.map((item) => item.value)) * 2) / 2 + 0.25;
  const x = (date) => maxTime === minTime ? width / 2 : pad.left + ((date.getTime() - minTime) / (maxTime - minTime)) * (width - pad.left - pad.right);
  const y = (value) => pad.top + ((maxValue - value) / Math.max(0.01, maxValue - minValue)) * (height - pad.top - pad.bottom);
  const points = records.map((item) => `${x(item.date)},${y(item.value)}`).join(" ");
  const area = `${pad.left},${height - pad.bottom} ${points} ${x(records.at(-1).date)},${height - pad.bottom}`;
  const recordItems = registerGroups(groups, scoreIndex, "record", records);
  return `<svg class="line-chart" viewBox="0 0 ${width} ${height}" role="img" aria-label="Personal record progression"><defs><linearGradient id="report-area" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="var(--accent)" stop-opacity=".38"/><stop offset="1" stop-color="var(--accent)" stop-opacity="0"/></linearGradient></defs><polygon points="${area}" fill="url(#report-area)"/><polyline points="${points}" fill="none" stroke="var(--accent)" stroke-width="4" stroke-linejoin="round" stroke-linecap="round"/>${recordItems.map((item) => `<circle data-group="${item.groupId}" cx="${x(item.date)}" cy="${y(item.value)}" r="5"><title>${escapeHtml(item.title)}: ${formatStar(item.value)} stars</title></circle>`).join("")}<text x="${pad.left}" y="${height - 8}">${escapeHtml(records[0].date.toLocaleDateString())}</text><text x="${width - pad.right}" y="${height - 8}" text-anchor="end">${escapeHtml(records.at(-1).date.toLocaleDateString())}</text></svg>`;
}

function scatterSvg(points, groups, scoreIndex) {
  if (!points.length) return `<div class="empty">No PP data yet.</div>`;
  const width = 760;
  const height = 280;
  const pad = { left: 55, right: 24, top: 20, bottom: 38 };
  const minX = Math.floor(Math.min(...points.map((point) => point.x)) * 2) / 2;
  const maxX = Math.ceil(Math.max(...points.map((point) => point.x)) * 2) / 2;
  const maxY = Math.max(100, Math.ceil(Math.max(...points.map((point) => point.y)) / 100) * 100);
  const x = (value) => pad.left + ((value - minX) / Math.max(0.5, maxX - minX)) * (width - pad.left - pad.right);
  const y = (value) => pad.top + ((maxY - value) / maxY) * (height - pad.top - pad.bottom);
  const sampled = points.slice(0, 260);
  const groupItems = registerGroups(groups, scoreIndex, "scatter", sampled);
  return `<svg class="scatter" viewBox="0 0 ${width} ${height}" role="img" aria-label="PP compared with star rating">${[0, .5, 1].map((ratio) => `<line x1="${pad.left}" x2="${width - pad.right}" y1="${pad.top + (1 - ratio) * (height - pad.top - pad.bottom)}" y2="${pad.top + (1 - ratio) * (height - pad.top - pad.bottom)}"/>`).join("")}${groupItems.map((point, index) => `<circle data-group="${point.groupId}" class="series-fill-${index % 8}" cx="${x(point.x)}" cy="${y(point.y)}" r="5"><title>${escapeHtml(point.label)}: ${formatStar(point.x)} stars, ${Math.round(point.y)}pp</title></circle>`).join("")}<text x="${pad.left}" y="${height - 8}">${formatStar(minX)}★</text><text x="${width - pad.right}" y="${height - 8}" text-anchor="end">${formatStar(maxX)}★</text><text x="${pad.left - 8}" y="${pad.top + 4}" text-anchor="end">${maxY}pp</text></svg>`;
}

export function buildHtmlReport({ appData, scores, analytics, theme = "light", accent = "rose" }) {
  const summary = appData?.summary || {};
  const profile = appData?.state?.profile || {};
  const top = summary.top_pass;
  const groups = Object.create(null);
  const scoreIndex = Object.create(null);
  const distribution = registerGroups(groups, scoreIndex, "sr", analytics.distribution || []);
  const monthly = registerGroups(groups, scoreIndex, "month", analytics.monthly || []);
  const accuracy = registerGroups(groups, scoreIndex, "accuracy", analytics.accuracyBands || []);
  const ppBands = registerGroups(groups, scoreIndex, "pp", analytics.ppBands || []);
  const mods = registerGroups(groups, scoreIndex, "mods", analytics.mods || []);
  const artists = registerGroups(groups, scoreIndex, "artist", analytics.artists || []);
  const ranks = registerGroups(groups, scoreIndex, "rank", analytics.ranks || []);
  const accentColor = ACCENTS[accent] || ACCENTS.rose;
  const generatedAt = new Date();
  const username = profile.username || "osu! player";
  const tableRows = [...scores]
    .sort((a, b) => Number(b.star_rating) - Number(a.star_rating) || (Number(b.pp) || 0) - (Number(a.pp) || 0))
    .slice(0, 100);
  const topGroup = top ? registerGroups(groups, scoreIndex, "top", [{ scores: [top] }])[0] : null;

  return `<!doctype html>
<html lang="en" data-theme="${theme === "dark" ? "dark" : "light"}">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1"/>
<meta name="color-scheme" content="light dark"/>
<title>Peak Finder report - ${escapeHtml(username)}</title>
<style>
:root{--accent:${accentColor};--accent-soft:color-mix(in srgb,var(--accent) 16%,transparent);--bg:#f5f2f6;--panel:#fff;--panel2:#faf7fb;--text:#302832;--muted:#786d77;--line:#e7dce5;--shadow:0 18px 50px rgba(43,25,38,.09);--s0:#eb6aa7;--s1:#8f7adb;--s2:#55a1d5;--s3:#55ad92;--s4:#df8667;--s5:#d7a542;--s6:#4da6a8;--s7:#a77bb4;font-family:Inter,"Segoe UI Variable","Segoe UI",system-ui,sans-serif;color-scheme:light}
html[data-theme="dark"]{--bg:#19161c;--panel:#252129;--panel2:#2d2830;--text:#fff8fc;--muted:#c1b5bf;--line:#463d48;--shadow:0 22px 60px rgba(0,0,0,.3);color-scheme:dark}
*{box-sizing:border-box}body{margin:0;background:radial-gradient(circle at 15% 0,var(--accent-soft),transparent 28rem),var(--bg);color:var(--text)}button,a{font:inherit}button{color:inherit}.shell{width:min(1580px,calc(100% - 48px));margin:auto;padding:28px 0 70px}.report-head{display:flex;justify-content:space-between;gap:24px;align-items:center;margin-bottom:28px}.report-head h1{font-size:clamp(30px,4vw,56px);line-height:1;margin:5px 0 8px;letter-spacing:-.055em}.eyebrow{color:var(--accent);font-size:11px;font-weight:800;letter-spacing:.11em;text-transform:uppercase}.report-head p,.panel-head p{margin:0;color:var(--muted)}.theme{border:1px solid var(--line);border-radius:999px;background:var(--panel);padding:9px 14px;cursor:pointer}.hero{display:grid;grid-template-columns:minmax(0,1.45fr) minmax(360px,.55fr);gap:20px;margin-bottom:20px}.peak{min-height:330px;padding:30px;border:1px solid var(--line);border-radius:26px;background:linear-gradient(135deg,color-mix(in srgb,var(--accent) 75%,#28202a),#302432);color:white;box-shadow:var(--shadow);display:flex;flex-direction:column;overflow:hidden;position:relative}.peak:after{content:"";position:absolute;width:340px;height:340px;border:54px solid rgba(255,255,255,.09);border-radius:50%;right:-120px;bottom:-190px}.peak h2{font-size:clamp(28px,4vw,52px);line-height:1.02;margin:auto 0 7px;max-width:760px;letter-spacing:-.045em}.peak p{margin:0;color:rgba(255,255,255,.78)}.peak .number{font-size:clamp(62px,8vw,108px);font-weight:850;letter-spacing:-.08em;line-height:.85}.peak .number small{font-size:14px;letter-spacing:0}.peak button{align-self:flex-start;border:0;border-radius:999px;padding:9px 13px;background:rgba(255,255,255,.16);color:white;cursor:pointer}.metrics{display:grid;grid-template-columns:1fr 1fr;gap:12px}.metric{padding:20px;border:1px solid var(--line);border-radius:20px;background:var(--panel);box-shadow:var(--shadow)}.metric span{display:block;color:var(--muted);font-size:11px}.metric strong{display:block;font-size:clamp(24px,3vw,42px);letter-spacing:-.05em;margin:4px 0}.metric small{color:var(--muted)}.grid{display:grid;grid-template-columns:repeat(12,minmax(0,1fr));gap:20px}.panel{border:1px solid var(--line);border-radius:22px;background:var(--panel);box-shadow:var(--shadow);padding:22px;min-width:0}.span-12{grid-column:span 12}.span-8{grid-column:span 8}.span-7{grid-column:span 7}.span-6{grid-column:span 6}.span-5{grid-column:span 5}.span-4{grid-column:span 4}.panel-head{display:flex;justify-content:space-between;align-items:flex-start;gap:14px;margin-bottom:18px}.panel-head h2{font-size:20px;margin:3px 0 0;letter-spacing:-.035em}.panel-head small{color:var(--muted)}button[data-group],svg [data-group]{cursor:pointer}.vertical-bars{height:270px;display:flex;align-items:stretch;gap:9px}.vertical-bars button{flex:1;border:0;background:transparent;display:grid;grid-template-rows:22px 1fr 26px;gap:5px;align-items:end;min-width:0}.vertical-bars i{display:block;width:100%;border-radius:8px 8px 3px 3px;background:linear-gradient(180deg,var(--accent),color-mix(in srgb,var(--accent) 60%,#9b7de2));transition:.15s}.vertical-bars button:hover i{filter:brightness(1.08);transform:translateY(-2px)}.vertical-bars small,.vertical-bars .bar-value{font-size:9px;color:var(--muted)}.vertical-bars .bar-value{font-weight:800;color:var(--text)}.line-chart,.scatter{width:100%;height:280px}.line-chart text,.scatter text{fill:var(--muted);font-size:10px}.line-chart circle,.scatter circle{fill:var(--accent);stroke:var(--panel);stroke-width:3;cursor:pointer}.scatter line{stroke:var(--line);stroke-width:1}.horizontal-bars{display:grid;gap:13px}.horizontal-bars button{border:0;background:transparent;padding:0;display:grid;grid-template-columns:minmax(0,1fr) auto;gap:6px;text-align:left}.horizontal-bars button>span{white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font-size:12px}.horizontal-bars strong{font-size:11px}.horizontal-bars em{grid-column:1/-1;height:8px;border-radius:99px;background:var(--panel2);overflow:hidden}.horizontal-bars em i{height:100%;display:block;border-radius:inherit}.dot{width:8px;height:8px;border-radius:50%;display:inline-block;margin-right:8px}.donut-layout{display:grid;grid-template-columns:minmax(160px,.8fr) minmax(160px,1fr);gap:18px;align-items:center}.donut{position:relative;max-width:230px;margin:auto}.donut svg{width:100%;transform:rotate(-90deg)}.donut-base{fill:none;stroke:var(--panel2);stroke-width:16}.donut-segment{fill:none;stroke-width:16;transition:.15s}.donut-segment:hover{stroke-width:20}.donut>div{position:absolute;inset:0;display:grid;place-content:center;text-align:center}.donut>div strong{font-size:28px}.donut>div span{font-size:10px;color:var(--muted)}.donut-legend{display:grid;gap:7px}.donut-legend button{border:0;border-radius:10px;background:transparent;padding:7px;display:grid;grid-template-columns:auto 1fr auto;gap:2px;align-items:center;text-align:left}.donut-legend button:hover{background:var(--panel2)}.donut-legend span,.donut-legend strong{font-size:10px}.monthly-bars{height:260px;display:flex;gap:8px;align-items:stretch}.monthly-bars button{flex:1;border:0;background:transparent;display:grid;grid-template-rows:18px 1fr 22px 17px;align-items:end;gap:3px;min-width:0}.monthly-bars button>i{width:100%;display:block;border-radius:7px 7px 2px 2px}.monthly-bars span,.monthly-bars small,.monthly-bars em{font-size:8px;color:var(--muted);font-style:normal}.monthly-bars span{color:var(--text);font-weight:800}.monthly-bars em{color:var(--accent)}.series-0,.series-bg-0{background:var(--s0)}.series-1,.series-bg-1{background:var(--s1)}.series-2,.series-bg-2{background:var(--s2)}.series-3,.series-bg-3{background:var(--s3)}.series-4,.series-bg-4{background:var(--s4)}.series-5,.series-bg-5{background:var(--s5)}.series-6,.series-bg-6{background:var(--s6)}.series-7,.series-bg-7{background:var(--s7)}.series-stroke-0{stroke:var(--s0)}.series-stroke-1{stroke:var(--s1)}.series-stroke-2{stroke:var(--s2)}.series-stroke-3{stroke:var(--s3)}.series-stroke-4{stroke:var(--s4)}.series-stroke-5{stroke:var(--s5)}.series-stroke-6{stroke:var(--s6)}.series-stroke-7{stroke:var(--s7)}.series-fill-0{fill:var(--s0)}.series-fill-1{fill:var(--s1)}.series-fill-2{fill:var(--s2)}.series-fill-3{fill:var(--s3)}.series-fill-4{fill:var(--s4)}.series-fill-5{fill:var(--s5)}.series-fill-6{fill:var(--s6)}.series-fill-7{fill:var(--s7)}.table-wrap{overflow:auto}.score-table{width:100%;border-collapse:collapse;font-size:11px}.score-table th{padding:10px;color:var(--muted);text-align:left;border-bottom:1px solid var(--line)}.score-table td{padding:10px;border-bottom:1px solid var(--line)}.score-table a{color:inherit;text-decoration:none}.score-table a:hover{color:var(--accent)}.score-table .num{text-align:right;white-space:nowrap}.report-note{margin-top:20px;color:var(--muted);font-size:10px;text-align:center}.empty{min-height:220px;display:grid;place-items:center;color:var(--muted)}dialog{width:min(720px,calc(100% - 28px));max-height:min(820px,calc(100vh - 28px));padding:0;border:1px solid var(--line);border-radius:24px;background:var(--panel);color:var(--text);box-shadow:0 30px 100px rgba(0,0,0,.35)}dialog::backdrop{background:rgba(20,14,19,.65);backdrop-filter:blur(6px)}.dialog-head{position:sticky;top:0;background:var(--panel);padding:18px 20px;border-bottom:1px solid var(--line);display:flex;justify-content:space-between;gap:12px;align-items:center;z-index:1}.dialog-head h2{font-size:20px;margin:3px 0}.dialog-head button{border:1px solid var(--line);border-radius:50%;width:34px;height:34px;background:var(--panel2);cursor:pointer}.dialog-list{padding:12px;display:grid;gap:8px}.map-row{display:grid;grid-template-columns:1fr auto;gap:10px;padding:12px;border:1px solid var(--line);border-radius:14px;color:inherit;text-decoration:none}.map-row:hover{border-color:var(--accent);background:var(--panel2)}.map-row strong{display:block;font-size:12px}.map-row span{display:block;color:var(--muted);font-size:9px;margin-top:3px}.map-row b{text-align:right;color:var(--accent);font-size:14px}.map-row small{display:block;color:var(--muted);font-weight:400;margin-top:3px}.dialog-empty{padding:40px;text-align:center;color:var(--muted)}
@media(max-width:1000px){.hero{grid-template-columns:1fr}.span-8,.span-7,.span-6,.span-5,.span-4{grid-column:span 12}}
@media(max-width:620px){.shell{width:min(100% - 22px,1580px);padding-top:18px}.report-head{align-items:flex-start}.report-head h1{font-size:36px}.metrics{grid-template-columns:1fr 1fr}.metric{padding:14px}.panel{padding:16px}.donut-layout{grid-template-columns:1fr}.vertical-bars{gap:4px}.vertical-bars small{transform:rotate(-35deg);white-space:nowrap}.score-table th:nth-child(4),.score-table td:nth-child(4),.score-table th:nth-child(5),.score-table td:nth-child(5){display:none}}
@media print{body{background:white}.shell{width:100%;padding:0}.theme{display:none}.panel,.metric,.peak{box-shadow:none;break-inside:avoid}dialog{display:none}}
</style>
</head>
<body>
<main class="shell">
<header class="report-head"><div><div class="eyebrow">Peak Finder · portable HTML report</div><h1>${escapeHtml(username)}'s stable scorebook</h1><p>Generated ${escapeHtml(generatedAt.toLocaleString())}. Every score in this report was saved as a verified osu!stable play.</p></div><button class="theme" id="theme-toggle">Toggle theme</button></header>
<section class="hero">
${top ? `<article class="peak"><div class="eyebrow" style="color:white">Highest recorded pass</div><div class="number">${formatStar(top.star_rating)}<small> stars</small></div><h2>${escapeHtml(top.title)}</h2><p>${escapeHtml(top.artist)} / ${escapeHtml(top.difficulty_name)} · ${escapeHtml(modLabel(top.mods))} · ${top.pp != null ? `${Math.round(top.pp)}pp` : "No PP"}</p><button data-group="${topGroup.groupId}">Show this map</button></article>` : `<article class="peak"><div class="eyebrow" style="color:white">Highest recorded pass</div><h2>No peak imported yet</h2><p>Run the full history import in Peak Finder, then export the report again.</p></article>`}
<div class="metrics"><article class="metric"><span>Peak maps</span><strong>${Number(summary.unique_maps || 0).toLocaleString()}</strong><small>one best pass per difficulty</small></article><article class="metric"><span>Verified scores</span><strong>${Number(summary.qualifying_scores || scores.length || 0).toLocaleString()}</strong><small>osu!stable only</small></article><article class="metric"><span>Average SR</span><strong>${summary.average_star_rating ? formatStar(summary.average_star_rating) : "-"}</strong><small>across saved scores</small></article><article class="metric"><span>Last 30 days</span><strong>${Number(summary.recent_30_days || 0).toLocaleString()}</strong><small>qualifying recent plays</small></article></div>
</section>
<section class="grid">
<article class="panel span-7"><header class="panel-head"><div><div class="eyebrow">Difficulty landscape</div><h2>Where the passes sit</h2></div><small>Click a bar to see maps</small></header>${distributionHtml(distribution)}</article>
<article class="panel span-5"><header class="panel-head"><div><div class="eyebrow">Personal best</div><h2>Record progression</h2></div><small>Click a point</small></header>${progressionSvg(analytics.records || [], groups, scoreIndex)}</article>
<article class="panel span-4"><header class="panel-head"><div><div class="eyebrow">Accuracy mix</div><h2>Performance bands</h2></div><small>Click a segment</small></header>${donutHtml(accuracy, "scored plays")}</article>
<article class="panel span-4"><header class="panel-head"><div><div class="eyebrow">PP range</div><h2>Performance points</h2></div><small>Click a band</small></header>${horizontalBarsHtml(ppBands, (value) => `${value} plays`)}</article>
<article class="panel span-4"><header class="panel-head"><div><div class="eyebrow">Grade mix</div><h2>Ranks earned</h2></div><small>Click a rank</small></header>${donutHtml(ranks, "ranked scores")}</article>
<article class="panel span-8"><header class="panel-head"><div><div class="eyebrow">Performance shape</div><h2>Star rating vs. PP</h2></div><small>Click a point to see the map</small></header>${scatterSvg(analytics.starPp || [], groups, scoreIndex)}</article>
<article class="panel span-4"><header class="panel-head"><div><div class="eyebrow">Play style</div><h2>Most-used mod sets</h2></div><small>Click a row</small></header>${horizontalBarsHtml(mods)}</article>
<article class="panel span-7"><header class="panel-head"><div><div class="eyebrow">Last 12 months</div><h2>Monthly activity</h2></div><small>Count + monthly peak</small></header>${monthlyHtml(monthly)}</article>
<article class="panel span-5"><header class="panel-head"><div><div class="eyebrow">Map taste</div><h2>Most-played artists</h2></div><small>Click an artist</small></header>${horizontalBarsHtml(artists)}</article>
<article class="panel span-12"><header class="panel-head"><div><div class="eyebrow">Top shelf</div><h2>Highest star-rating scores</h2></div><small>Top ${tableRows.length.toLocaleString()} in this report</small></header><div class="table-wrap"><table class="score-table"><thead><tr><th>SR</th><th>Map</th><th>Mods</th><th>PP</th><th>Accuracy</th><th>Rank</th><th>Date</th></tr></thead><tbody>${tableRows.map((score) => `<tr><td><strong>${formatStar(score.star_rating)}</strong></td><td><a href="${escapeHtml(scoreHref(score))}" target="_blank" rel="noreferrer">${escapeHtml(score.artist)} - ${escapeHtml(score.title)} <small>/${escapeHtml(score.difficulty_name)}</small></a></td><td>${escapeHtml(modLabel(score.mods))}</td><td class="num">${score.pp != null ? `${Math.round(score.pp)}pp` : "-"}</td><td class="num">${score.accuracy != null ? `${(Number(score.accuracy) * 100).toFixed(2)}%` : "-"}</td><td>${escapeHtml(displayRank(score))}</td><td>${escapeHtml(score.ended_at ? new Date(score.ended_at).toLocaleDateString() : "-")}</td></tr>`).join("")}</tbody></table></div></article>
</section>
<p class="report-note">This single HTML file contains the report styling, charts, and map index. Map links open on osu!'s website.</p>
</main>
<dialog id="maps"><div class="dialog-head"><div><div class="eyebrow">Maps in this slice</div><h2 id="dialog-title">Selected maps</h2><p id="dialog-subtitle"></p></div><button id="dialog-close" aria-label="Close">×</button></div><div class="dialog-list" id="dialog-list"></div></dialog>
<script id="report-data" type="application/json">${safeJson({ groups, scores: scoreIndex })}</script>
<script>
const report=JSON.parse(document.getElementById('report-data').textContent);const groups=report.groups||{};const scores=report.scores||{};const dialog=document.getElementById('maps');const list=document.getElementById('dialog-list');const title=document.getElementById('dialog-title');const subtitle=document.getElementById('dialog-subtitle');const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#039;'}[c]));const star=n=>(Math.floor((Number(n)+1e-9)*10)/10).toFixed(1);function href(s){return s.scoreId?'https://osu.ppy.sh/scores/'+encodeURIComponent(s.ruleset)+'/'+encodeURIComponent(s.scoreId):'https://osu.ppy.sh/beatmaps/'+encodeURIComponent(s.beatmapId)}function openGroup(id,label){const rows=(groups[id]||[]).map(key=>scores[key]).filter(Boolean);title.textContent=label||'Selected maps';subtitle.textContent=rows.length.toLocaleString()+' matching score'+(rows.length===1?'':'s');list.innerHTML=rows.length?rows.sort((a,b)=>b.sr-a.sr).map(s=>'<a class="map-row" href="'+esc(href(s))+'" target="_blank" rel="noreferrer"><span><strong>'+esc(s.title)+'</strong><span>'+esc(s.artist)+' / '+esc(s.difficulty)+'</span><span>'+esc(s.mode)+' · '+esc(s.mods)+' · '+(s.accuracy==null?'No accuracy':s.accuracy.toFixed(2)+'%')+'</span></span><b>'+star(s.sr)+'★<small>'+(s.pp==null?'No PP':Math.round(s.pp)+'pp')+' · '+esc(s.rank)+'</small></b></a>').join(''):'<div class="dialog-empty">No maps in this slice.</div>';dialog.showModal()}document.addEventListener('click',e=>{const target=e.target.closest('[data-group]');if(!target)return;e.preventDefault();const label=target.title||target.textContent.trim().replace(/\\s+/g,' ');openGroup(target.dataset.group,label)});document.getElementById('dialog-close').addEventListener('click',()=>dialog.close());dialog.addEventListener('click',e=>{if(e.target===dialog)dialog.close()});document.getElementById('theme-toggle').addEventListener('click',()=>{document.documentElement.dataset.theme=document.documentElement.dataset.theme==='dark'?'light':'dark'});
</script>
</body>
</html>`;
}
