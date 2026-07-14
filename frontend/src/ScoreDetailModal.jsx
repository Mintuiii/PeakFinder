import { useEffect } from "react";
import { displayRank, fallbackImage, formatDate, formatStar, MODE_LABELS, modLabel } from "./analytics";
import Icon from "./Icons";

function hrefFor(score) {
  return score?.score_id
    ? `https://osu.ppy.sh/scores/${score.ruleset}/${score.score_id}`
    : `https://osu.ppy.sh/beatmaps/${score?.beatmap_id}`;
}

function Stat({ label, value, note }) {
  return <div className="score-detail-stat"><span>{label}</span><strong>{value}</strong>{note && <small>{note}</small>}</div>;
}

export default function ScoreDetailModal({ detail, onClose, onExplore }) {
  const score = detail?.score;

  useEffect(() => {
    if (!score) return undefined;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const onKey = (event) => { if (event.key === "Escape") onClose?.(); };
    window.addEventListener("keydown", onKey);
    return () => {
      document.body.style.overflow = previousOverflow;
      window.removeEventListener("keydown", onKey);
    };
  }, [score, onClose]);

  if (!score) return null;
  const rank = displayRank(score);
  const stats = score.statistics || {};
  const hitStats = [
    ["300 / Great", stats.great],
    ["100 / OK", stats.ok],
    ["50 / Meh", stats.meh],
    ["Miss", stats.miss],
  ].filter(([, value]) => value != null);

  return (
    <div className="score-detail-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose?.(); }}>
      <section className="score-detail-dialog" role="dialog" aria-modal="true" aria-labelledby="score-detail-title">
        <div className="score-detail-hero" style={score.cover_url ? { "--detail-cover": `url(${score.cover_url})` } : {}}>
          {score.cover_url && <img src={score.cover_url} alt="" onError={fallbackImage} />}
          <div className="score-detail-hero-shade" />
          <button type="button" className="score-detail-close" onClick={onClose} aria-label="Close score details"><Icon name="close" /></button>
          <div className="score-detail-hero-copy">
            <div className="eyebrow">Selected from a visualization</div>
            <h2 id="score-detail-title">{score.title}</h2>
            <p>{score.artist} / {score.difficulty_name}</p>
            <div className="score-detail-pills">
              <span className="stable-badge compact"><span className="status-dot done" />stable</span>
              <span>{MODE_LABELS[score.ruleset] || score.ruleset}</span>
              <span>{modLabel(score.mods)}</span>
              {score.is_peak && <span className="peak-badge">personal peak</span>}
            </div>
          </div>
          <div className="score-detail-rating"><strong>{formatStar(score.star_rating)}</strong><span>stars</span></div>
        </div>

        <div className="score-detail-body">
          <div className="score-detail-stats">
            <Stat label="Stable rank" value={rank} note={rank === "?" ? "refresh needed" : "legacy criteria"} />
            <Stat label="Accuracy" value={score.accuracy != null ? `${(Number(score.accuracy) * 100).toFixed(2)}%` : "-"} />
            <Stat label="Performance" value={score.pp != null ? `${Math.round(score.pp)}pp` : "No PP"} />
            <Stat label="Max combo" value={score.max_combo != null ? Number(score.max_combo).toLocaleString() : "-"} />
            <Stat label="Played" value={formatDate(score.ended_at)} />
          </div>

          <div className="score-detail-lower">
            <article className="score-detail-context">
              <div className="eyebrow">Why this opened</div>
              <h3>{detail.title || "One matching score"}</h3>
              <p>{detail.subtitle || "This chart selection represents exactly one saved score, so Peak Finder opened it directly."}</p>
              <div className="score-detail-source-note"><Icon name="rank" size={18} /><span>{rank === "?" ? "This older row needs a cached full-history refresh before its stable letter grade can be shown." : "The letter grade is recalculated from osu!stable criteria rather than the API's lazer grade."}</span></div>
            </article>

            <article className="score-detail-hits">
              <div className="eyebrow">Hit results</div>
              {hitStats.length ? (
                <div className="hit-stat-grid">{hitStats.map(([label, value]) => <div key={label}><span>{label}</span><strong>{Number(value).toLocaleString()}</strong></div>)}</div>
              ) : (
                <div className="score-detail-empty"><Icon name="info" /><span>Detailed hit counts will appear after this score is refreshed.</span></div>
              )}
            </article>
          </div>
        </div>

        <footer className="score-detail-footer">
          <button type="button" className="button button-secondary" onClick={() => onExplore?.([score], detail.title || score.title)}><Icon name="list" /> Open in Score Explorer</button>
          <a className="button button-primary" href={hrefFor(score)} target="_blank" rel="noreferrer">Open osu! score <Icon name="external" size={15} /></a>
        </footer>
      </section>
    </div>
  );
}
