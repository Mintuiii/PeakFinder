import { useEffect, useMemo, useState } from "react";
import { displayRank, fallbackImage, formatDate, formatStar, MODE_LABELS, modLabel, scoreIdentity } from "./analytics";
import Icon from "./Icons";

const RANK_CLASS = {
  XH: "rank-ss", X: "rank-ss", SH: "rank-s", S: "rank-s",
  A: "rank-a", B: "rank-b", C: "rank-c", D: "rank-d",
};

function hrefFor(score) {
  return score.score_id
    ? `https://osu.ppy.sh/scores/${score.ruleset}/${score.score_id}`
    : `https://osu.ppy.sh/beatmaps/${score.beatmap_id}`;
}

function uniqueScores(rows = []) {
  const seen = new Set();
  return rows.filter((score) => {
    const key = scoreIdentity(score);
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}

function topCounts(rows, getter, limit = 4) {
  const counts = new Map();
  for (const row of rows) {
    const key = getter(row) || "Unknown";
    counts.set(key, (counts.get(key) || 0) + 1);
  }
  return [...counts.entries()]
    .map(([label, count]) => ({ label, count }))
    .sort((a, b) => b.count - a.count || String(a.label).localeCompare(String(b.label)))
    .slice(0, limit);
}

export default function ScoreDrawer({ selection, onClose, onExplore }) {
  const [search, setSearch] = useState("");
  const [sort, setSort] = useState("sr");

  useEffect(() => {
    if (!selection) return undefined;
    setSearch("");
    setSort("sr");
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const handleKey = (event) => { if (event.key === "Escape") onClose(); };
    window.addEventListener("keydown", handleKey);
    return () => {
      document.body.style.overflow = previousOverflow;
      window.removeEventListener("keydown", handleKey);
    };
  }, [selection, onClose]);

  const source = useMemo(() => uniqueScores(selection?.scores || []), [selection]);
  const rows = useMemo(() => {
    const query = search.trim().toLowerCase();
    const filtered = query
      ? source.filter((score) => `${score.artist} ${score.title} ${score.difficulty_name} ${modLabel(score.mods)} ${displayRank(score)} ${score.pp || ""}`.toLowerCase().includes(query))
      : source;
    return [...filtered].sort((a, b) => {
      if (sort === "pp") return (Number(b.pp) || -1) - (Number(a.pp) || -1) || Number(b.star_rating) - Number(a.star_rating);
      if (sort === "date") return new Date(b.ended_at || 0) - new Date(a.ended_at || 0);
      if (sort === "accuracy") return (Number(b.accuracy) || -1) - (Number(a.accuracy) || -1) || Number(b.star_rating) - Number(a.star_rating);
      if (sort === "name") return `${a.artist} ${a.title}`.localeCompare(`${b.artist} ${b.title}`);
      return Number(b.star_rating) - Number(a.star_rating) || (Number(b.pp) || -1) - (Number(a.pp) || -1);
    });
  }, [source, search, sort]);

  if (!selection) return null;

  const top = [...source].sort((a, b) => Number(b.star_rating) - Number(a.star_rating))[0];
  const maxSr = top ? Number(top.star_rating) || 0 : 0;
  const ppRows = source.filter((score) => score.pp != null);
  const bestPp = ppRows.length ? Math.max(...ppRows.map((score) => Number(score.pp) || 0)) : null;
  const accuracyRows = source.filter((score) => score.accuracy != null);
  const averageAccuracy = accuracyRows.length
    ? accuracyRows.reduce((sum, score) => sum + Number(score.accuracy), 0) / accuracyRows.length
    : null;
  const peakCount = source.filter((score) => score.is_peak).length;
  const modes = topCounts(source, (score) => MODE_LABELS[score.ruleset] || score.ruleset);
  const ranks = topCounts(source, (score) => displayRank(score));
  const mods = topCounts(source, (score) => modLabel(score.mods));

  return (
    <div className="score-drawer-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>
      <aside className="score-drawer score-drawer-rich" role="dialog" aria-modal="true" aria-labelledby="score-drawer-title">
        <header className="score-drawer-header">
          <div>
            <span>Selected from a visualization</span>
            <h2 id="score-drawer-title">{selection.title}</h2>
            <p>{selection.subtitle || `${source.length.toLocaleString()} matching scores. Search, sort, or carry this exact slice into Score Explorer.`}</p>
          </div>
          <button type="button" className="icon-button" onClick={onClose} aria-label="Close map list"><Icon name="close" /></button>
        </header>

        {top && (
          <a className="drawer-featured" href={hrefFor(top)} target="_blank" rel="noreferrer" style={top.cover_url ? { "--drawer-cover": `url(${top.cover_url})` } : {}}>
            <div className="drawer-featured-shade" />
            <div><span>Hardest in this selection</span><strong>{top.title}</strong><small>{top.artist} / {top.difficulty_name}</small><em>{MODE_LABELS[top.ruleset] || top.ruleset} · {modLabel(top.mods)}</em></div>
            <b>{formatStar(top.star_rating)}<small>stars</small></b>
          </a>
        )}

        <div className="score-drawer-summary score-drawer-summary-rich">
          <div><span>Scores</span><strong>{source.length.toLocaleString()}</strong><small>{peakCount ? `${peakCount} personal peak${peakCount === 1 ? "" : "s"}` : "chart selection"}</small></div>
          <div><span>Highest SR</span><strong>{maxSr ? formatStar(maxSr) : "-"}</strong><small>floored display</small></div>
          <div><span>Best PP</span><strong>{bestPp != null ? `${Math.round(bestPp)}pp` : "-"}</strong><small>{ppRows.length.toLocaleString()} with PP</small></div>
          <div><span>Average acc</span><strong>{averageAccuracy != null ? `${(averageAccuracy * 100).toFixed(2)}%` : "-"}</strong><small>{accuracyRows.length.toLocaleString()} scored plays</small></div>
        </div>

        <div className="drawer-insight-grid">
          <MiniBreakdown title="Modes" items={modes} />
          <MiniBreakdown title="Stable ranks" items={ranks} rank />
          <MiniBreakdown title="Mod sets" items={mods} />
        </div>

        <div className="score-drawer-tools">
          <label className="search-box">
            <Icon name="search" size={16} />
            <input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Search within this chart slice" />
          </label>
          <select value={sort} onChange={(event) => setSort(event.target.value)} aria-label="Sort selected maps">
            <option value="sr">Highest SR</option>
            <option value="pp">Highest PP</option>
            <option value="accuracy">Highest accuracy</option>
            <option value="date">Newest</option>
            <option value="name">Map name</option>
          </select>
        </div>

        <div className="score-drawer-list">
          {rows.map((score, index) => {
            const rank = displayRank(score);
            return (
              <a className="drawer-score drawer-score-rich" href={hrefFor(score)} target="_blank" rel="noreferrer" key={scoreIdentity(score)}>
                <span className="drawer-position">{String(index + 1).padStart(2, "0")}</span>
                {score.cover_url ? <img src={score.cover_url} alt="" loading="lazy" onError={fallbackImage} /> : <span className="drawer-cover-placeholder" />}
                <span className="drawer-score-copy">
                  <strong>{score.title}</strong>
                  <small>{score.artist} / {score.difficulty_name}</small>
                  <span>{MODE_LABELS[score.ruleset] || score.ruleset} · {modLabel(score.mods)} · {formatDate(score.ended_at)}</span>
                </span>
                <span className="drawer-score-numbers">
                  <b>{formatStar(score.star_rating)}★</b>
                  <small>{score.pp != null ? `${Math.round(score.pp)}pp` : "No PP"} · {score.accuracy != null ? `${(Number(score.accuracy) * 100).toFixed(2)}%` : "No acc"}</small>
                  <i className={`rank-badge ${RANK_CLASS[rank] || ""}`} title={rank === "?" ? "Refresh needed for exact stable grade" : "osu!stable grade"}>{rank}</i>
                </span>
                <Icon name="external" size={15} />
              </a>
            );
          })}
          {!rows.length && (
            <div className="drawer-empty"><Icon name="search" /><strong>No matching maps</strong><span>Try a different search.</span></div>
          )}
        </div>

        <footer className="score-drawer-footer">
          <span>{rows.length.toLocaleString()} of {source.length.toLocaleString()} shown</span>
          <button type="button" className="button button-primary" onClick={() => onExplore?.(source, selection.title)} disabled={!source.length}>
            <Icon name="list" /> Open this slice in Score Explorer
          </button>
        </footer>
      </aside>
    </div>
  );
}

function MiniBreakdown({ title, items, rank = false }) {
  const max = Math.max(1, ...items.map((item) => item.count));
  return (
    <article className="drawer-mini-breakdown">
      <span>{title}</span>
      <div>{items.map((item) => (
        <div key={item.label}>
          <strong className={rank ? `rank-text ${RANK_CLASS[item.label] || ""}` : ""}>{item.label}</strong>
          <i><b style={{ width: `${Math.max(8, (item.count / max) * 100)}%` }} /></i>
          <small>{item.count}</small>
        </div>
      ))}</div>
    </article>
  );
}
