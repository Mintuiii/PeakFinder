import { useEffect, useMemo, useState } from "react";
import { api } from "./api";
import Icon from "./Icons";
import { displayRank, fallbackImage, formatDate, formatStar, gameplayModAcronyms, MODE_LABELS, modLabel, scoreIdentity } from "./analytics";

const RANK_CLASS = {
  XH: "rank-ss", X: "rank-ss", SH: "rank-s", S: "rank-s",
  A: "rank-a", B: "rank-b", C: "rank-c", D: "rank-d",
};

const RANK_ORDER = {
  XH: 0,
  X: 1,
  SH: 2,
  S: 3,
  A: 4,
  B: 5,
  C: 6,
  D: 7,
};

function rankGroup(rank) {
  if (rank === "XH" || rank === "X") return "SS";
  if (rank === "SH" || rank === "S") return "S";
  if (["A", "B", "C", "D"].includes(rank)) return rank;
  return "other";
}

function numericValue(value) {
  if (value == null || value === "") return null;
  const number = Number(value);
  return Number.isFinite(number) ? number : null;
}

function compareMissingLast(left, right, direction) {
  if (left == null && right == null) return 0;
  if (left == null) return 1;
  if (right == null) return -1;
  const multiplier = direction === "asc" ? 1 : -1;
  if (left < right) return -1 * multiplier;
  if (left > right) return 1 * multiplier;
  return 0;
}

function compareScores(a, b, key, direction) {
  let result = 0;

  if (key === "sr") {
    result = compareMissingLast(numericValue(a.star_rating), numericValue(b.star_rating), direction);
  } else if (key === "date") {
    const left = a.ended_at ? new Date(a.ended_at).getTime() : null;
    const right = b.ended_at ? new Date(b.ended_at).getTime() : null;
    result = compareMissingLast(left, right, direction);
  } else if (key === "pp") {
    result = compareMissingLast(numericValue(a.pp), numericValue(b.pp), direction);
  } else if (key === "accuracy") {
    result = compareMissingLast(numericValue(a.accuracy), numericValue(b.accuracy), direction);
  } else if (key === "rank") {
    result = compareMissingLast(RANK_ORDER[displayRank(a)] ?? null, RANK_ORDER[displayRank(b)] ?? null, direction);
  } else {
    const left = `${a.artist} ${a.title}`.toLowerCase();
    const right = `${b.artist} ${b.title}`.toLowerCase();
    result = left.localeCompare(right) * (direction === "asc" ? 1 : -1);
  }

  if (result !== 0) return result;

  const starTieBreak = compareMissingLast(numericValue(a.star_rating), numericValue(b.star_rating), "desc");
  if (starTieBreak !== 0) return starTieBreak;

  const dateA = a.ended_at ? new Date(a.ended_at).getTime() : null;
  const dateB = b.ended_at ? new Date(b.ended_at).getTime() : null;
  return compareMissingLast(dateA, dateB, "desc");
}

export default function Explorer({ peaks, scores, range, onClearRange, selection, onClearSelection }) {
  const [scope, setScope] = useState("peaks");
  const [layout, setLayout] = useState("table");
  const [search, setSearch] = useState("");
  const [mode, setMode] = useState("all");
  const [mod, setMod] = useState("all");
  const [grade, setGrade] = useState("all");
  const [sort, setSort] = useState("sr-desc");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(50);
  const [exporting, setExporting] = useState(false);
  const [exportStatus, setExportStatus] = useState(null);

  const source = scope === "peaks" ? peaks : scores;
  const selectionKeys = useMemo(() => new Set(selection?.keys || []), [selection]);
  const selectedSource = selectionKeys.size
    ? source.filter((score) => selectionKeys.has(scoreIdentity(score)))
    : source;
  const mods = useMemo(() => {
    const values = new Set();
    selectedSource.forEach((score) => gameplayModAcronyms(score.mods).forEach((value) => values.add(value)));
    return [...values].sort();
  }, [selectedSource]);

  const filtered = useMemo(() => {
    const query = search.trim().toLowerCase();
    const rows = selectedSource.filter((score) => {
      if (mode !== "all" && score.ruleset !== mode) return false;
      if (mod !== "all" && !gameplayModAcronyms(score.mods).includes(mod)) return false;
      if (grade !== "all" && rankGroup(displayRank(score)) !== grade) return false;
      if (range && !(score.star_rating >= range.min && score.star_rating < range.max)) return false;
      if (query) {
        const haystack = `${score.artist} ${score.title} ${score.difficulty_name} ${modLabel(score.mods)} ${displayRank(score)} ${score.pp || ""}`.toLowerCase();
        if (!haystack.includes(query)) return false;
      }
      return true;
    });

    const [key, direction] = sort.split("-");
    return [...rows].sort((a, b) => compareScores(a, b, key, direction));
  }, [selectedSource, search, mode, mod, grade, sort, range]);

  const perPage = layout === "table" ? pageSize : Math.max(12, Math.round(pageSize / 2));
  const pages = Math.max(1, Math.ceil(filtered.length / perPage));
  const visible = filtered.slice((page - 1) * perPage, page * perPage);

  useEffect(() => setPage(1), [scope, layout, search, mode, mod, grade, sort, range, selection, pageSize]);
  useEffect(() => { if (selection?.keys?.length) setScope("all"); }, [selection]);
  useEffect(() => {
    if (page > pages) setPage(pages);
  }, [page, pages]);

  const exportCsv = async () => {
    setExporting(true);
    setExportStatus(null);
    try {
      const result = await api.saveCsv(scope);
      setExportStatus({
        type: "success",
        text: `Saved ${result.rows.toLocaleString()} row${result.rows === 1 ? "" : "s"} to ${result.path}`,
        canOpen: Boolean(result.saved_to_downloads),
      });
    } catch (err) {
      setExportStatus({ type: "error", text: err.message });
    } finally {
      setExporting(false);
    }
  };

  const openExports = async () => {
    try {
      await api.openExports();
    } catch (err) {
      setExportStatus({ type: "error", text: err.message, canOpen: false });
    }
  };

  return (
    <section className="explorer-section">
      <div className="section-heading-row">
        <div>
          <div className="eyebrow">Score shelf</div>
          <h2>Find any pass without the digging</h2>
          <p>Browse one peak per map or every verified osu!stable score saved in your local library.</p>
        </div>
        <button type="button" className="button button-secondary" onClick={exportCsv} disabled={exporting}>
          {exporting ? <span className="spinner spinner-light" /> : <Icon name="download" />}
          {exporting ? "Saving..." : "Export CSV"}
        </button>
      </div>

      {exportStatus && (
        <div className={`export-status ${exportStatus.type}`} role="status">
          <Icon name={exportStatus.type === "success" ? "check" : "warning"} size={16} />
          <span>{exportStatus.text}</span>
          {exportStatus.canOpen && (
            <button type="button" className="export-open" onClick={openExports}>
              <Icon name="folder" size={14} /> Open folder
            </button>
          )}
          <button type="button" className="export-dismiss" onClick={() => setExportStatus(null)} aria-label="Dismiss export message"><Icon name="close" size={14} /></button>
        </div>
      )}

      <div className="explorer-toolbar panel">
        <div className="segmented-control">
          <button type="button" className={scope === "peaks" ? "active" : ""} onClick={() => setScope("peaks")}>Peak maps <span>{peaks.length}</span></button>
          <button type="button" className={scope === "all" ? "active" : ""} onClick={() => setScope("all")}>All scores <span>{scores.length}</span></button>
        </div>
        <label className="search-box">
          <Icon name="search" />
          <input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Search map, artist, difficulty, mods, rank, or PP" />
        </label>
        <select value={mode} onChange={(event) => setMode(event.target.value)} aria-label="Filter by mode">
          <option value="all">All modes</option>
          <option value="osu">osu!standard</option>
          <option value="taiko">osu!taiko</option>
          <option value="fruits">osu!catch</option>
          <option value="mania">osu!mania</option>
        </select>
        <select value={mod} onChange={(event) => setMod(event.target.value)} aria-label="Filter by mod">
          <option value="all">All mods</option>
          {mods.map((value) => <option value={value} key={value}>{value}</option>)}
        </select>
        <select value={grade} onChange={(event) => setGrade(event.target.value)} aria-label="Filter by rank">
          <option value="all">All ranks</option>
          <option value="SS">SS ranks</option>
          <option value="S">S ranks</option>
          <option value="A">A ranks</option>
          <option value="B">B ranks</option>
          <option value="C">C ranks</option>
          <option value="D">D ranks</option>
          <option value="other">Unranked / unknown</option>
        </select>
        <select value={sort} onChange={(event) => setSort(event.target.value)} aria-label="Sort scores">
          <option value="sr-desc">Highest SR</option>
          <option value="sr-asc">Lowest SR</option>
          <option value="pp-desc">Highest PP</option>
          <option value="pp-asc">Lowest PP</option>
          <option value="rank-asc">Best rank</option>
          <option value="rank-desc">Lowest rank</option>
          <option value="accuracy-desc">Highest accuracy</option>
          <option value="accuracy-asc">Lowest accuracy</option>
          <option value="date-desc">Newest</option>
          <option value="date-asc">Oldest</option>
          <option value="title-asc">Map name</option>
        </select>
        <select className="page-size-select" value={pageSize} onChange={(event) => setPageSize(Number(event.target.value))} aria-label="Rows per page">
          <option value={25}>25 rows</option>
          <option value={50}>50 rows</option>
          <option value={100}>100 rows</option>
          <option value={200}>200 rows</option>
        </select>
        <div className="layout-switch">
          <button type="button" className={layout === "table" ? "active" : ""} onClick={() => setLayout("table")} aria-label="Table view"><Icon name="list" /></button>
          <button type="button" className={layout === "cards" ? "active" : ""} onClick={() => setLayout("cards")} aria-label="Card view"><Icon name="grid" /></button>
        </div>
      </div>

      <div className="filter-summary">
        <span><strong>{filtered.length.toLocaleString()}</strong> result{filtered.length === 1 ? "" : "s"}</span>
        {selectionKeys.size > 0 && (
          <button type="button" className="filter-pill visualization-filter" onClick={onClearSelection}>
            From chart: {selection?.title || "selected maps"} <Icon name="close" size={13} />
          </button>
        )}
        {grade !== "all" && (
          <button type="button" className="filter-pill" onClick={() => setGrade("all")}>
            {grade === "other" ? "Unknown rank" : `${grade} rank`} <Icon name="close" size={13} />
          </button>
        )}
        {range && (
          <button type="button" className="filter-pill" onClick={onClearRange}>
            {range.label} stars <Icon name="close" size={13} />
          </button>
        )}
      </div>

      {layout === "table" ? <ScoreTable rows={visible} sort={sort} onSort={setSort} /> : <ScoreCards rows={visible} />}

      {filtered.length > perPage && (
        <div className="pagination">
          <button type="button" disabled={page === 1} onClick={() => setPage((value) => value - 1)}>Previous</button>
          <span>Page {page} of {pages}</span>
          <button type="button" disabled={page === pages} onClick={() => setPage((value) => value + 1)}>Next</button>
        </div>
      )}
    </section>
  );
}

function ScoreTable({ rows, sort, onSort }) {
  return (
    <div className="score-table-wrap panel">
      <table className="score-table">
        <thead>
          <tr>
            <SortableHeader label="SR" sortKey="sr" defaultDirection="desc" sort={sort} onSort={onSort} />
            <SortableHeader label="Map" sortKey="title" defaultDirection="asc" sort={sort} onSort={onSort} />
            <th>Client</th>
            <th>Mode</th>
            <th>Mods</th>
            <SortableHeader label="PP" sortKey="pp" defaultDirection="desc" sort={sort} onSort={onSort} />
            <SortableHeader label="Accuracy" sortKey="accuracy" defaultDirection="desc" sort={sort} onSort={onSort} />
            <SortableHeader label="Rank" sortKey="rank" defaultDirection="asc" sort={sort} onSort={onSort} />
            <SortableHeader label="Date" sortKey="date" defaultDirection="desc" sort={sort} onSort={onSort} />
          </tr>
        </thead>
        <tbody>
          {rows.map((score) => <ScoreRow score={score} key={score.score_key || `${score.beatmap_id}-${score.ended_at}`} />)}
          {!rows.length && <tr><td colSpan="9"><EmptyResults /></td></tr>}
        </tbody>
      </table>
    </div>
  );
}

function SortableHeader({ label, sortKey, defaultDirection, sort, onSort }) {
  const [activeKey, direction] = sort.split("-");
  const active = activeKey === sortKey;
  const nextDirection = active ? (direction === "asc" ? "desc" : "asc") : defaultDirection;
  const ariaSort = active ? (direction === "asc" ? "ascending" : "descending") : "none";

  return (
    <th aria-sort={ariaSort}>
      <button type="button" className={`table-sort ${active ? "active" : ""}`} onClick={() => onSort(`${sortKey}-${nextDirection}`)}>
        <span>{label}</span>
        <span aria-hidden="true">{active ? (direction === "asc" ? "↑" : "↓") : "↕"}</span>
      </button>
    </th>
  );
}

function ScoreRow({ score }) {
  const href = score.score_id
    ? `https://osu.ppy.sh/scores/${score.ruleset}/${score.score_id}`
    : `https://osu.ppy.sh/beatmaps/${score.beatmap_id}`;
  return (
    <tr>
      <td><strong className="sr-value">{formatStar(score.star_rating)}</strong></td>
      <td>
        <a className="map-cell" href={href} target="_blank" rel="noreferrer">
          {score.cover_url ? <img src={score.cover_url} alt="" loading="lazy" onError={fallbackImage} /> : <span className="cover-placeholder" />}
          <span><strong>{score.title}</strong><small>{score.artist} / {score.difficulty_name}</small></span>
          {score.manual && <i className="source-badge">manual</i>}
          {score.is_peak && <i className="peak-badge">peak</i>}
        </a>
      </td>
      <td><span className="stable-badge"><span className="status-dot done" />stable</span></td>
      <td><span className="mode-badge">{MODE_LABELS[score.ruleset] || score.ruleset}</span></td>
      <td><ModBadges mods={score.mods} /></td>
      <td className="numeric">{score.pp != null ? Math.round(score.pp) : "-"}</td>
      <td className="numeric">{score.accuracy != null ? `${(score.accuracy * 100).toFixed(2)}%` : "-"}</td>
      <td><StableRankBadge score={score} /></td>
      <td className="date-cell">{formatDate(score.ended_at)}</td>
    </tr>
  );
}

function ScoreCards({ rows }) {
  if (!rows.length) return <div className="panel"><EmptyResults /></div>;
  return (
    <div className="score-card-grid">
      {rows.map((score) => {
        const href = score.score_id
          ? `https://osu.ppy.sh/scores/${score.ruleset}/${score.score_id}`
          : `https://osu.ppy.sh/beatmaps/${score.beatmap_id}`;
        return (
          <a className="score-card" href={href} target="_blank" rel="noreferrer" key={score.score_key || `${score.beatmap_id}-${score.ended_at}`}>
            <div className="score-card-cover" style={score.cover_url ? { backgroundImage: `url(${score.cover_url})` } : {}}>
              <div className="score-card-sr"><strong>{formatStar(score.star_rating)}</strong><span>stars</span></div>
              {score.is_peak && <span className="peak-ribbon">personal peak</span>}
            </div>
            <div className="score-card-body">
              <strong>{score.title}</strong>
              <span>{score.artist}</span>
              <small>{score.difficulty_name}</small>
              <div className="score-card-performance">
                <StableRankBadge score={score} />
                <strong>{score.pp != null ? `${Math.round(score.pp)}pp` : "No PP"}</strong>
              </div>
              <div className="score-card-meta"><ModBadges mods={score.mods} /><span>{score.accuracy != null ? `${(score.accuracy * 100).toFixed(2)}%` : "-"}</span></div>
              <div className="score-card-footer"><span className="stable-badge compact"><span className="status-dot done" />stable</span><span>{MODE_LABELS[score.ruleset] || score.ruleset}</span><span>{formatDate(score.ended_at)}</span></div>
            </div>
          </a>
        );
      })}
    </div>
  );
}

function StableRankBadge({ score }) {
  const rank = displayRank(score);
  const pending = rank === "?";
  return <span className={`rank-badge ${RANK_CLASS[rank] || ""} ${pending ? "rank-pending" : ""}`} title={pending ? "Exact osu!stable rank needs a cached history refresh" : "osu!stable grade"}>{rank}</span>;
}

function ModBadges({ mods }) {
  const values = gameplayModAcronyms(mods);
  if (!values.length) return <span className="no-mod">NM</span>;
  return <div className="mod-list">{values.map((value) => <span key={value}>{value}</span>)}</div>;
}

function EmptyResults() {
  return (
    <div className="empty-results">
      <div className="empty-results-icon"><Icon name="search" /></div>
      <strong>No matching scores</strong>
      <span>Try clearing a filter or run a sync to add more plays.</span>
    </div>
  );
}
