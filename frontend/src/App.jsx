import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api } from "./api";
import { buildAnalytics, fallbackImage, formatDate, formatRelative, formatStar, modLabel, MODE_LABELS, scoreIdentity } from "./analytics";
import {
  ActivityHeatmap,
  BreakdownBars,
  CompactBars,
  DistributionChart,
  DonutChart,
  MonthlyChart,
  ProgressionChart,
  ScatterChart,
  ScoreMini,
  StarPpScatter,
  TopScoreChart,
} from "./Charts";
import Explorer from "./Explorer";
import HelpTour from "./HelpTour";
import Icon from "./Icons";
import ManualScoreModal from "./ManualScoreModal";
import { buildHtmlReport } from "./report";
import ScoreDetailModal from "./ScoreDetailModal";
import ScoreDrawer from "./ScoreDrawer";
import SettingsModal from "./SettingsModal";
import SyncPanel from "./SyncPanel";

const TABS = [
  ["overview", "Home", "home"],
  ["explorer", "Scores", "list"],
  ["activity", "Insights", "calendar"],
];

const ACCENT_OPTIONS = [
  { id: "rose", label: "Rose", color: "#eb6aa7" },
  { id: "violet", label: "Violet", color: "#9275dc" },
  { id: "sky", label: "Sky", color: "#4e9ad3" },
  { id: "mint", label: "Mint", color: "#4da88d" },
  { id: "peach", label: "Peach", color: "#dc7d5d" },
  { id: "amber", label: "Amber", color: "#d89b38" },
  { id: "aqua", label: "Aqua", color: "#3aa7a4" },
];

const UI_SCALES = [0.85, 1, 1.15, 1.3];

function storedChoice(key, choices, fallback) {
  const value = window.localStorage.getItem(key);
  return choices.includes(value) ? value : fallback;
}

function initialTheme() {
  const saved = window.localStorage.getItem("peak-finder-theme");
  if (saved === "light" || saved === "dark") return saved;
  return window.matchMedia?.("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

function initialAccent() {
  const saved = window.localStorage.getItem("peak-finder-accent");
  return ACCENT_OPTIONS.some((option) => option.id === saved) ? saved : "rose";
}

function initialScale() {
  const value = Number(window.localStorage.getItem("peak-finder-ui-scale"));
  return UI_SCALES.includes(value) ? value : 1;
}

export default function App() {
  const [appData, setAppData] = useState(null);
  const [peaks, setPeaks] = useState([]);
  const [scores, setScores] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [reportStatus, setReportStatus] = useState(null);
  const [reporting, setReporting] = useState(false);
  const [tab, setTab] = useState("overview");
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [manualOpen, setManualOpen] = useState(false);
  const [activeBin, setActiveBin] = useState(null);
  const [theme, setTheme] = useState(initialTheme);
  const [accent, setAccent] = useState(initialAccent);
  const [uiScale, setUiScale] = useState(initialScale);
  const [density, setDensity] = useState(() => storedChoice("peak-finder-density", ["compact", "comfortable"], "comfortable"));
  const [canvas, setCanvas] = useState(() => storedChoice("peak-finder-canvas", ["focused", "wide"], "wide"));
  const [background, setBackground] = useState(() => storedChoice("peak-finder-background", ["plain", "dots", "glow"], "glow"));
  const [visualizer, setVisualizer] = useState(null);
  const [scoreSelection, setScoreSelection] = useState(null);
  const [scoreDetail, setScoreDetail] = useState(null);
  const [explorerSelection, setExplorerSelection] = useState(null);
  const [helpOpen, setHelpOpen] = useState(false);
  const [isFullscreen, setIsFullscreen] = useState(Boolean(document.fullscreenElement));
  const wasRunning = useRef(false);

  const load = useCallback(async () => {
    try {
      const [nextApp, nextPeaks, nextScores] = await Promise.all([
        api.app(),
        api.passes("peaks"),
        api.passes("all"),
      ]);
      setAppData(nextApp);
      setPeaks(nextPeaks);
      setScores(nextScores);
      setError("");
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    document.documentElement.style.colorScheme = theme;
    window.localStorage.setItem("peak-finder-theme", theme);
    const themeColor = document.querySelector('meta[name="theme-color"]');
    themeColor?.setAttribute("content", theme === "dark" ? "#19161c" : "#f7f3f7");
  }, [theme]);

  useEffect(() => {
    document.documentElement.dataset.accent = accent;
    window.localStorage.setItem("peak-finder-accent", accent);
  }, [accent]);

  useEffect(() => {
    document.documentElement.style.setProperty("--ui-zoom", String(uiScale));
    document.documentElement.style.setProperty("--ui-width", `${100 / uiScale}%`);
    window.localStorage.setItem("peak-finder-ui-scale", String(uiScale));
  }, [uiScale]);

  useEffect(() => {
    document.documentElement.dataset.density = density;
    document.documentElement.dataset.canvas = canvas;
    document.documentElement.dataset.background = background;
    window.localStorage.setItem("peak-finder-density", density);
    window.localStorage.setItem("peak-finder-canvas", canvas);
    window.localStorage.setItem("peak-finder-background", background);
  }, [density, canvas, background]);

  useEffect(() => {
    const updateViewport = () => {
      const width = window.innerWidth;
      const height = window.innerHeight;
      const root = document.documentElement;
      root.dataset.viewport = width >= 1900 ? "ultrawide" : width >= 1500 ? "wide" : width >= 980 ? "desktop" : width >= 680 ? "tablet" : "mobile";
      root.dataset.windowShape = width / Math.max(1, height) > 1.85 ? "wide" : "standard";
      root.dataset.fullscreen = document.fullscreenElement ? "true" : "false";
      setIsFullscreen(Boolean(document.fullscreenElement));
    };
    updateViewport();
    window.addEventListener("resize", updateViewport);
    document.addEventListener("fullscreenchange", updateViewport);
    return () => {
      window.removeEventListener("resize", updateViewport);
      document.removeEventListener("fullscreenchange", updateViewport);
    };
  }, []);

  useEffect(() => {
    if (!appData?.settings?.configured) return;
    if (window.localStorage.getItem("peak-finder-help-hidden") === "1") return;
    if (window.sessionStorage.getItem("peak-finder-help-shown") === "1") return;
    window.sessionStorage.setItem("peak-finder-help-shown", "1");
    setHelpOpen(true);
  }, [appData?.settings?.configured]);

  useEffect(() => {
    if (!appData?.scan?.running) return undefined;
    wasRunning.current = true;
    const timer = window.setInterval(async () => {
      try {
        const scan = await api.scanStatus();
        setAppData((current) => current ? { ...current, scan } : current);
        if (!scan.running && wasRunning.current) {
          wasRunning.current = false;
          await load();
        }
      } catch {
        // The next poll will retry.
      }
    }, 900);
    return () => window.clearInterval(timer);
  }, [appData?.scan?.running, load]);

  const settings = appData?.settings || {};
  const summary = appData?.summary || {};
  const state = appData?.state || {};
  const threshold = Number(settings.min_star_rating ?? 9);
  const configured = Boolean(settings.configured);
  const firstRun = !configured;
  const top = summary.top_pass;
  const analytics = useMemo(() => buildAnalytics(scores, threshold), [scores, threshold]);
  const selectedRange = activeBin == null ? null : analytics.distribution[activeBin];

  const startScan = async (kind = "auto", force = false) => {
    try {
      setError("");
      await api.startScan(kind, force);
      await load();
      setTab("overview");
    } catch (err) {
      setError(err.message);
      if (err.message.toLowerCase().includes("setup")) setSettingsOpen(true);
    }
  };

  const stopScan = async () => {
    try {
      await api.stopScan();
    } catch (err) {
      setError(err.message);
    }
  };

  const saveSettings = async () => {
    await load();
    setSettingsOpen(false);
  };

  const dataRestored = async (result) => {
    await load();
    setError("");
    setNotice(
      `Data restored: ${result.scores.toLocaleString()} scores and ${result.difficulty_cache.toLocaleString()} cached difficulty calculations are ready.`
    );
    if (result.configured) setSettingsOpen(false);
  };

  const rebuild = async () => {
    if (!window.confirm("Rebuild your verified osu!stable library from play history? Cached star calculations will be kept.")) return;
    setSettingsOpen(false);
    await startScan("rebuild", true);
  };

  const openScoreSelection = useCallback((title, source, subtitle = "Open a score or carry this exact chart slice into Score Explorer.") => {
    const rows = Array.isArray(source)
      ? source
      : source?.scores?.length
        ? source.scores
        : source?.score
          ? [source.score]
          : [];
    const seen = new Set();
    const unique = rows.filter((score) => {
      const key = scoreIdentity(score);
      if (seen.has(key)) return false;
      seen.add(key);
      return true;
    });
    if (!unique.length) return;
    setVisualizer(null);
    if (unique.length === 1) {
      setScoreSelection(null);
      setScoreDetail({ title, subtitle, score: unique[0] });
      return;
    }
    setScoreDetail(null);
    setScoreSelection({ title, subtitle, scores: unique });
  }, []);

  const openSelectionInExplorer = useCallback((rows, title) => {
    setExplorerSelection({
      title,
      keys: rows.map(scoreIdentity),
    });
    setActiveBin(null);
    setScoreSelection(null);
    setScoreDetail(null);
    setVisualizer(null);
    setTab("explorer");
  }, []);

  const toggleFullscreen = useCallback(async () => {
    try {
      if (document.fullscreenElement) await document.exitFullscreen();
      else await document.documentElement.requestFullscreen();
    } catch (err) {
      setError(err?.message || "Fullscreen is not available in this window.");
    }
  }, []);

  const closeHelp = useCallback(({ dontShowAgain = false } = {}) => {
    if (dontShowAgain) window.localStorage.setItem("peak-finder-help-hidden", "1");
    else window.localStorage.removeItem("peak-finder-help-hidden");
    setHelpOpen(false);
  }, []);

  const exportHtmlReport = useCallback(async () => {
    if (!scores.length) {
      setError("Import at least one score before exporting a visual report.");
      return;
    }
    setReporting(true);
    setReportStatus(null);
    try {
      const content = buildHtmlReport({ appData, scores, analytics, theme, accent });
      const result = await api.saveHtml(content, scores.length);
      setReportStatus({
        type: "success",
        text: `Saved an interactive HTML report with ${result.rows.toLocaleString()} scores to ${result.path}`,
        canOpen: Boolean(result.saved_to_downloads),
      });
    } catch (err) {
      setReportStatus({ type: "error", text: err.message, canOpen: false });
    } finally {
      setReporting(false);
    }
  }, [accent, analytics, appData, scores, theme]);

  if (loading && !appData) {
    return (
      <div className="app-loading">
        <div className="app-loading-icon"><Icon name="chart" size={28} /></div>
        <strong>Opening Peak Finder</strong>
        <span className="loading-line" />
      </div>
    );
  }

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="topbar-inner">
          <button type="button" className="brand" onClick={() => setTab("overview")}>
            <div>
              <strong><span className="brand-full">Peak Finder</span><span className="brand-short">PF</span></strong>
              <small>stable scorebook</small>
            </div>
          </button>

          <nav className="main-nav" aria-label="Main navigation">
            {TABS.map(([value, label, icon]) => (
              <button type="button" key={value} className={tab === value ? "active" : ""} onClick={() => setTab(value)}>
                <Icon name={icon} size={16} />
                <span>{label}</span>
              </button>
            ))}
          </nav>

          <div className="topbar-actions">
            <button type="button" className="help-top" onClick={() => setHelpOpen(true)} aria-label="Open help and tutorial" title="Help and tutorial"><Icon name="help" size={17} /><span>Help</span></button>
            <ViewPicker
              scale={uiScale}
              onScale={setUiScale}
              density={density}
              onDensity={setDensity}
              canvas={canvas}
              onCanvas={setCanvas}
              background={background}
              onBackground={setBackground}
              fullscreen={isFullscreen}
              onFullscreen={toggleFullscreen}
            />
            <AccentPicker value={accent} onChange={setAccent} />
            <button
              type="button"
              className="theme-toggle"
              onClick={() => setTheme((current) => current === "dark" ? "light" : "dark")}
              aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} mode`}
              title={`Switch to ${theme === "dark" ? "light" : "dark"} mode`}
            >
              <Icon name={theme === "dark" ? "sun" : "moon"} size={17} />
              <span>{theme === "dark" ? "Light" : "Dark"}</span>
            </button>
            <button type="button" className="button button-secondary compact add-score-top" onClick={() => setManualOpen(true)} disabled={!configured}>
              <Icon name="plus" /> <span>Add score</span>
            </button>
            {state.profile ? (
              <button type="button" className="profile-chip" onClick={() => setSettingsOpen(true)}>
                <img src={state.profile.avatar_url || ""} alt="" onError={fallbackImage} />
                <span><strong>{state.profile.username}</strong><small>Settings</small></span>
                <Icon name="settings" size={16} />
              </button>
            ) : (
              <button type="button" className="icon-button top-settings" onClick={() => setSettingsOpen(true)} aria-label="Settings"><Icon name="settings" /></button>
            )}
          </div>
        </div>
      </header>

      <main className="page-wrap">
        {error && (
          <div className="global-error"><Icon name="warning" /><span>{error}</span><button type="button" onClick={() => setError("")}><Icon name="close" size={15} /></button></div>
        )}
        {notice && (
          <div className="global-success"><Icon name="check" /><span>{notice}</span><button type="button" onClick={() => setNotice("")}><Icon name="close" size={15} /></button></div>
        )}
        {reportStatus && (
          <div className={`global-${reportStatus.type === "success" ? "success" : "error"} report-export-status`}>
            <Icon name={reportStatus.type === "success" ? "check" : "warning"} />
            <span>{reportStatus.text}</span>
            {reportStatus.canOpen && <button type="button" className="inline-action" onClick={() => api.openExports()}><Icon name="folder" size={14} /> Open folder</button>}
            <button type="button" onClick={() => setReportStatus(null)} aria-label="Dismiss"><Icon name="close" size={15} /></button>
          </div>
        )}
        {summary.stable_rank_pending > 0 && configured && (
          <div className="refresh-banner rank-refresh-banner">
            <Icon name="rank" />
            <span><strong>{Number(summary.stable_rank_pending).toLocaleString()} older score{summary.stable_rank_pending === 1 ? "" : "s"} need stable grades.</strong> Their API-provided lazer rank is hidden until hit statistics are refreshed; the difficulty cache is reused.</span>
            <button type="button" onClick={() => startScan("full", true)}>Refresh grades</button>
          </div>
        )}
        {appData?.needs_full_refresh && configured && (
          <div className="refresh-banner">
            <Icon name="warning" />
            <span>Your tracking rules changed. Refresh full history once so every result follows the new settings; cached star calculations are reused.</span>
            <button type="button" onClick={() => startScan("full", true)}>Refresh history</button>
          </div>
        )}

        {tab === "overview" && (
          <Overview
            appData={appData}
            top={top}
            summary={summary}
            analytics={analytics}
            activeBin={activeBin}
            onBin={(index, bin) => {
              setActiveBin(index);
              if (index != null && bin?.scores?.length) openScoreSelection(`${bin.label} star scores`, bin, `${bin.count.toLocaleString()} scores in this difficulty band.`);
            }}
            onStart={startScan}
            onStop={stopScan}
            onManual={() => setManualOpen(true)}
            onExplore={() => setTab("explorer")}
            onVisualize={setVisualizer}
            onScoreSelect={openScoreSelection}
            onExport={exportHtmlReport}
            reporting={reporting}
          />
        )}

        {tab === "explorer" && (
          <Explorer
            peaks={peaks}
            scores={scores}
            range={selectedRange}
            onClearRange={() => setActiveBin(null)}
            selection={explorerSelection}
            onClearSelection={() => setExplorerSelection(null)}
          />
        )}

        {tab === "activity" && (
          <ActivityView
            analytics={analytics}
            scores={scores}
            threshold={threshold}
            onVisualize={setVisualizer}
            onScoreSelect={openScoreSelection}
          />
        )}
      </main>

      <footer className="app-footer">
        <span>Local, private, and made for verified osu!stable scores.</span>
        <span>{summary.maps_scanned?.toLocaleString?.() || 0} map difficulties cached.</span>
      </footer>

      <SettingsModal
        open={firstRun || settingsOpen}
        settings={settings}
        profile={state.profile}
        firstRun={firstRun}
        scanRunning={Boolean(appData?.scan?.running)}
        onClose={() => setSettingsOpen(false)}
        onSaved={saveSettings}
        onRebuild={rebuild}
        onRestored={dataRestored}
      />
      <ManualScoreModal
        open={manualOpen}
        threshold={threshold}
        onClose={() => setManualOpen(false)}
        onImported={load}
      />
      <VisualizerModal view={visualizer} onClose={() => setVisualizer(null)} />
      <ScoreDrawer selection={scoreSelection} onClose={() => setScoreSelection(null)} onExplore={openSelectionInExplorer} />
      <ScoreDetailModal detail={scoreDetail} onClose={() => setScoreDetail(null)} onExplore={openSelectionInExplorer} />
      <HelpTour open={helpOpen && !firstRun} onClose={closeHelp} />
    </div>
  );
}

function ViewPicker({ scale, onScale, density, onDensity, canvas, onCanvas, background, onBackground, fullscreen, onFullscreen }) {
  const [open, setOpen] = useState(false);
  const wrapper = useRef(null);
  const index = UI_SCALES.indexOf(scale);

  useEffect(() => {
    if (!open) return undefined;
    const closeOutside = (event) => {
      if (!wrapper.current?.contains(event.target)) setOpen(false);
    };
    const closeWithEscape = (event) => {
      if (event.key === "Escape") setOpen(false);
    };
    window.addEventListener("pointerdown", closeOutside);
    window.addEventListener("keydown", closeWithEscape);
    return () => {
      window.removeEventListener("pointerdown", closeOutside);
      window.removeEventListener("keydown", closeWithEscape);
    };
  }, [open]);

  return (
    <div className="view-picker" ref={wrapper}>
      <div className="scale-quick" aria-label="Interface size">
        <button type="button" onClick={() => onScale(UI_SCALES[Math.max(0, index - 1)])} disabled={index <= 0} aria-label="Make the app smaller" title="Make the app smaller"><Icon name="zoomOut" size={15} /></button>
        <button type="button" className="scale-readout" onClick={() => setOpen((current) => !current)} aria-expanded={open} title="Display settings">{Math.round(scale * 100)}%</button>
        <button type="button" onClick={() => onScale(UI_SCALES[Math.min(UI_SCALES.length - 1, index + 1)])} disabled={index >= UI_SCALES.length - 1} aria-label="Make the app larger" title="Make the app larger"><Icon name="zoomIn" size={15} /></button>
        <button type="button" className={fullscreen ? "is-active" : ""} onClick={onFullscreen} aria-label={fullscreen ? "Exit fullscreen" : "Enter fullscreen"} title={fullscreen ? "Exit fullscreen" : "Use the full screen"}><Icon name={fullscreen ? "exitFullscreen" : "fullscreen"} size={15} /></button>
      </div>
      {open && (
        <div className="view-popover" role="dialog" aria-label="Display settings">
          <div className="view-popover-heading"><strong>Display</strong><small>Saved on this device</small></div>
          <PreferenceRow label="Interface size" description="Changes the tables, text, cards, and controls.">
            <div className="stepper">
              <button type="button" onClick={() => onScale(UI_SCALES[Math.max(0, index - 1)])} disabled={index <= 0}>−</button>
              <strong>{Math.round(scale * 100)}%</strong>
              <button type="button" onClick={() => onScale(UI_SCALES[Math.min(UI_SCALES.length - 1, index + 1)])} disabled={index >= UI_SCALES.length - 1}>+</button>
            </div>
          </PreferenceRow>
          <PreferenceRow label="Spacing" description="Compact fits more scores on screen.">
            <MiniSegmented value={density} onChange={onDensity} options={[["compact", "Compact"], ["comfortable", "Comfy"]]} />
          </PreferenceRow>
          <PreferenceRow label="Canvas" description="Wide uses more of a full-screen monitor.">
            <MiniSegmented value={canvas} onChange={onCanvas} options={[["focused", "Focused"], ["wide", "Wide"]]} />
          </PreferenceRow>
          <PreferenceRow label="Fullscreen" description="Let the grid and charts use the entire monitor.">
            <button type="button" className="fullscreen-preference" onClick={onFullscreen}><Icon name={fullscreen ? "exitFullscreen" : "fullscreen"} size={15} />{fullscreen ? "Exit" : "Enter"}</button>
          </PreferenceRow>
          <PreferenceRow label="Background" description="Choose how quiet or colorful the app feels.">
            <MiniSegmented value={background} onChange={onBackground} options={[["plain", "Plain"], ["dots", "Dots"], ["glow", "Glow"]]} />
          </PreferenceRow>
        </div>
      )}
    </div>
  );
}

function PreferenceRow({ label, description, children }) {
  return <div className="preference-row"><div><strong>{label}</strong><small>{description}</small></div>{children}</div>;
}

function MiniSegmented({ value, onChange, options }) {
  return <div className="mini-segmented">{options.map(([id, label]) => <button type="button" key={id} className={value === id ? "active" : ""} onClick={() => onChange(id)}>{label}</button>)}</div>;
}

function AccentPicker({ value, onChange }) {
  const [open, setOpen] = useState(false);
  const wrapper = useRef(null);

  useEffect(() => {
    if (!open) return undefined;
    const closeOutside = (event) => {
      if (!wrapper.current?.contains(event.target)) setOpen(false);
    };
    const closeWithEscape = (event) => {
      if (event.key === "Escape") setOpen(false);
    };
    window.addEventListener("pointerdown", closeOutside);
    window.addEventListener("keydown", closeWithEscape);
    return () => {
      window.removeEventListener("pointerdown", closeOutside);
      window.removeEventListener("keydown", closeWithEscape);
    };
  }, [open]);

  return (
    <div className="accent-picker" ref={wrapper}>
      <button type="button" className="accent-toggle" onClick={() => setOpen((current) => !current)} aria-label="Change accent color" aria-expanded={open} title="Change accent color">
        <Icon name="palette" size={17} /><span>Accent</span>
      </button>
      {open && (
        <div className="accent-popover" role="dialog" aria-label="Accent color">
          <div className="accent-popover-heading"><strong>Accent color</strong><small>Applied to charts and controls</small></div>
          <div className="accent-options">
            {ACCENT_OPTIONS.map((option) => (
              <button type="button" key={option.id} className={value === option.id ? "active" : ""} onClick={() => { onChange(option.id); setOpen(false); }} aria-pressed={value === option.id}>
                <span className="accent-swatch" style={{ "--swatch": option.color }} /><span>{option.label}</span>{value === option.id && <Icon name="check" size={15} />}
              </button>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

function Overview({ appData, top, summary, analytics, activeBin, onBin, onStart, onStop, onManual, onExplore, onVisualize, onScoreSelect, onExport, reporting }) {
  return (
    <div className="overview-stack">
      <section className="overview-intro">
        <div>
          <div className="eyebrow">Your stable scorebook</div>
          <h1>See the shape of your hardest plays.</h1>
          <p>A visual home for every verified osu!stable peak, with the maps behind each chart one click away.</p>
          <div className="welcome-chips">
            <div className="stable-policy-chip"><Icon name="check" size={14} /><span><strong>osu!stable only</strong><small>stable ID + CL marker</small></span></div>
            {appData?.state?.last_recent_sync_at && <div className="last-sync-chip"><span className="status-dot done" />Last synced {formatRelative(appData.state.last_recent_sync_at)}</div>}
          </div>
        </div>
        <div className="overview-intro-actions">
          <button type="button" className="button button-secondary" onClick={onExplore}><Icon name="list" /> Browse scores</button>
          <button type="button" className="button button-primary" onClick={onExport} disabled={reporting || !summary.qualifying_scores}>
            {reporting ? <span className="spinner spinner-light" /> : <Icon name="download" />}
            {reporting ? "Building report..." : "Export visual report"}
          </button>
        </div>
      </section>

      <section className="overview-hero-grid">
        <PeakHero top={top} />
        <aside className="overview-side-stack">
          <div className="snapshot-grid">
            <StatCard label="Peak maps" value={summary.unique_maps || 0} note="best pass per difficulty" icon="spark" />
            <StatCard label="Stable scores" value={summary.qualifying_scores || 0} note="verified and saved" icon="list" />
            <StatCard label="Last 30 days" value={summary.recent_30_days || 0} note="recent qualifying plays" icon="clock" />
            <StatCard label="Average SR" value={summary.average_star_rating ? formatStar(summary.average_star_rating) : "-"} note={analytics.streak ? `${analytics.streak} day streak` : "across saved scores"} icon="chart" />
          </div>
          <SyncPanel appData={appData} onStart={onStart} onStop={onStop} onManual={onManual} compact />
        </aside>
      </section>

      <section className="dashboard-grid">
        <VisualizerPanel id="difficulty-distribution" className="span-7" eyebrow="Difficulty spread" title="Where your passes sit" hint="Click a bar to see its maps" action={activeBin != null ? <button type="button" onClick={onExplore}>Open filtered scores <Icon name="arrow" size={15} /></button> : null} onOpen={onVisualize}>
          <DistributionChart bins={analytics.distribution} activeRange={activeBin} onSelect={onBin} />
        </VisualizerPanel>
        <VisualizerPanel id="record-progression" className="span-5" eyebrow="Personal best" title="Record progression" hint="Click a point to see the record map" onOpen={onVisualize}>
          <ProgressionChart records={analytics.records} onSelect={(item) => onScoreSelect(`${formatStar(item.value)}★ record`, item, `${item.title} set this personal record on ${formatDate(item.date)}.`)} />
        </VisualizerPanel>
        <VisualizerPanel id="monthly-activity" className="span-8" eyebrow="Last 12 months" title="Monthly volume and peak" hint="Click a month to see every map" onOpen={onVisualize}>
          <MonthlyChart items={analytics.monthly} onSelect={(item) => onScoreSelect(item.longLabel, item, `${item.count} scores with a ${formatStar(item.max)}★ monthly peak.`)} />
        </VisualizerPanel>
        <VisualizerPanel id="accuracy-bands" className="span-4" eyebrow="Performance mix" title="Accuracy bands" hint="Click a segment to see maps" onOpen={onVisualize}>
          <DonutChart items={analytics.accuracyBands} centerLabel="scored plays" onSelect={(item) => onScoreSelect(`${item.label} accuracy`, item)} />
        </VisualizerPanel>
        <VisualizerPanel id="pp-bands" className="span-4" eyebrow="Performance points" title="PP distribution" hint="Click a band to see maps" onOpen={onVisualize}>
          <BreakdownBars items={analytics.ppBands} valueFormatter={(value) => `${value}`} onSelect={(item) => onScoreSelect(`${item.label}pp scores`, item)} />
        </VisualizerPanel>
        <VisualizerPanel id="artist-breakdown" className="span-4" eyebrow="Map taste" title="Most-played artists" hint="Click an artist to see maps" onOpen={onVisualize}>
          <BreakdownBars items={analytics.artists} limit={7} onSelect={(item) => onScoreSelect(item.label, item, `${item.count} saved scores by this artist.`)} />
        </VisualizerPanel>
        <VisualizerPanel id="mode-breakdown" className="span-4" eyebrow="Coverage" title="Scores by mode" hint="Click a segment to see maps" onOpen={onVisualize}>
          <DonutChart items={analytics.modes} centerLabel="scores" onSelect={(item) => onScoreSelect(`${item.label} scores`, item)} />
        </VisualizerPanel>
        <article className="panel chart-panel span-12 recent-panel">
          <PanelHeader eyebrow="Latest additions" title="Recent stable plays" hint="Click a map for details" action={<button type="button" onClick={onExplore}>View all</button>} />
          <div className="recent-score-list recent-score-grid">
            {analytics.recent.length ? analytics.recent.slice(0, 8).map((score) => <ScoreMini score={score} onClick={(item) => onScoreSelect(item.title, [item])} key={scoreIdentity(score)} />) : <div className="small-empty">No qualifying scores yet.</div>}
          </div>
        </article>
      </section>
    </div>
  );
}

function PeakHero({ top }) {
  if (!top) {
    return (
      <article className="peak-hero empty">
        <div className="empty-peak-icon"><Icon name="chart" size={32} /></div>
        <div><div className="eyebrow">Highest pass</div><h2>Your peak is waiting</h2><p>Run the first import to reveal the hardest ranked map you have passed.</p></div>
      </article>
    );
  }
  const href = top.score_id ? `https://osu.ppy.sh/scores/${top.ruleset}/${top.score_id}` : `https://osu.ppy.sh/beatmaps/${top.beatmap_id}`;
  return (
    <a className="peak-hero" href={href} target="_blank" rel="noreferrer" style={top.cover_url ? { "--cover": `url(${top.cover_url})` } : {}}>
      <div className="peak-hero-overlay" />
      <div className="peak-hero-content">
        <div className="eyebrow">Highest recorded pass</div>
        <div className="peak-number"><strong>{formatStar(top.star_rating)}</strong><span>stars</span></div>
        <div className="peak-map"><h2>{top.title}</h2><p>{top.artist} / {top.difficulty_name}</p></div>
        <div className="peak-meta">
          <span className="stable-badge compact"><span className="status-dot done" />stable</span>
          <span>{MODE_LABELS[top.ruleset] || top.ruleset}</span>
          <span>{modLabel(top.mods)}</span>
          <span>{top.pp != null ? `${Math.round(top.pp)}pp` : "No PP"}</span>
          <span>{top.accuracy != null ? `${(top.accuracy * 100).toFixed(2)}%` : "No accuracy"}</span>
          <span>{formatDate(top.ended_at)}</span>
        </div>
      </div>
      <Icon name="external" className="peak-external" />
    </a>
  );
}

function StatCard({ label, value, note, icon }) {
  return (
    <article className="stat-card panel">
      <div className="stat-icon"><Icon name={icon} /></div>
      <div><span>{label}</span><strong>{typeof value === "number" ? value.toLocaleString() : value}</strong><small>{note}</small></div>
    </article>
  );
}

function ActivityView({ analytics, scores, threshold, onVisualize, onScoreSelect }) {
  return (
    <section className="activity-section">
      <div className="section-heading-row insight-heading">
        <div><div className="eyebrow">Interactive insights</div><h2>Every pattern leads back to a map</h2><p>Click a day, dot, bar, rank, or record to open the scores behind it.</p></div>
        <div className="insight-summary"><span><strong>{scores.length.toLocaleString()}</strong> scores</span><span><strong>{analytics.records.length}</strong> records</span><span><strong>{analytics.streak}</strong> day streak</span></div>
      </div>
      <div className="dashboard-grid">
        <VisualizerPanel id="activity-calendar" className="span-12" eyebrow="Last 16 weeks" title="Activity calendar" hint="Click a day to see its maps" action={<span>{scores.length.toLocaleString()} verified stable scores</span>} onOpen={onVisualize}>
          <ActivityHeatmap days={analytics.calendar} onSelect={(item) => onScoreSelect(formatDate(item.date), item, `${item.count} scores on this day; highest was ${formatStar(item.max)}★.`)} />
        </VisualizerPanel>
        <VisualizerPanel id="accuracy-stars" className="span-7" eyebrow="Performance shape" title="Accuracy vs. star rating" hint="Click a dot to see its map" action={<span>Dot size reflects PP</span>} onOpen={onVisualize}>
          <ScatterChart points={analytics.scatter} threshold={threshold} onSelect={(item) => onScoreSelect(item.score.title, item)} />
        </VisualizerPanel>
        <VisualizerPanel id="grade-breakdown" className="span-5" eyebrow="Grade mix" title="Ranks earned" hint="Click a segment to see maps" onOpen={onVisualize}>
          <DonutChart items={analytics.ranks} centerLabel="ranked scores" onSelect={(item) => onScoreSelect(`${item.label} ranks`, item)} />
        </VisualizerPanel>
        <VisualizerPanel id="star-pp-shape" className="span-7" eyebrow="Performance points" title="Star rating vs. PP" hint="Click a dot to see its map" action={<span>Dot size reflects accuracy</span>} onOpen={onVisualize}>
          <StarPpScatter points={analytics.starPp} onSelect={(item) => onScoreSelect(item.score.title, item)} />
        </VisualizerPanel>
        <VisualizerPanel id="top-pp" className="span-5" eyebrow="Top shelf" title="Highest PP scores" hint="Click a row to see the map" onOpen={onVisualize}>
          <TopScoreChart items={analytics.topPp} onSelect={(item) => onScoreSelect(item.score.title, item)} />
        </VisualizerPanel>
        <VisualizerPanel id="weekday-rhythm" className="span-5" eyebrow="Weekly rhythm" title="Best days to play" hint="Click a day to see maps" onOpen={onVisualize}>
          <CompactBars items={analytics.weekdays} onSelect={(item) => onScoreSelect(`${item.label} plays`, item)} />
        </VisualizerPanel>
        <VisualizerPanel id="hour-rhythm" className="span-7" eyebrow="Daily rhythm" title="Time of day" hint="Click an hour to see maps" action={<span>Local browser time</span>} onOpen={onVisualize}>
          <CompactBars items={analytics.hours} formatter={(value) => ([0, 6, 12, 18, 23].includes(value) ? `${value}:00` : "")} onSelect={(item) => onScoreSelect(`Plays around ${item.label}:00`, item)} />
        </VisualizerPanel>
        <VisualizerPanel id="mod-breakdown" className="span-4" eyebrow="Play style" title="Most-used mod sets" hint="Click a row to see maps" onOpen={onVisualize}>
          <BreakdownBars items={analytics.mods} onSelect={(item) => onScoreSelect(`${item.label} scores`, item)} />
        </VisualizerPanel>
        <article className="panel chart-panel span-8 milestones-panel">
          <PanelHeader eyebrow="Milestones" title="Every new personal record" hint="Click a milestone to see the map" />
          <div className="milestone-list">
            {[...analytics.records].reverse().map((record) => (
              <button type="button" className="milestone" onClick={() => onScoreSelect(`${formatStar(record.value)}★ record`, record)} key={`${record.date}-${record.value}`}>
                <span className="milestone-dot" /><div><strong>{formatStar(record.value)} stars</strong><span>{record.title}</span></div><time>{formatDate(record.date)}</time>
              </button>
            ))}
            {!analytics.records.length && <div className="small-empty">No record milestones yet.</div>}
          </div>
        </article>
      </div>
    </section>
  );
}

function VisualizerPanel({ id, className = "", eyebrow, title, hint, action, children, onOpen }) {
  const open = () => onOpen?.({ id, eyebrow, title, hint, content: children });
  return (
    <article className={`panel chart-panel visualizer-panel visualizer-${id} ${className}`}>
      <PanelHeader eyebrow={eyebrow} title={title} hint={hint} action={<div className="visualizer-actions">{action}<button type="button" className="visualizer-open" onClick={open} aria-label={`Expand ${title}`} title={`Expand ${title}`}><Icon name="expand" size={15} /><span>Expand</span></button></div>} />
      <div className="visualizer-preview">{children}</div>
    </article>
  );
}

function VisualizerModal({ view, onClose }) {
  useEffect(() => {
    if (!view) return undefined;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const handleKeyDown = (event) => { if (event.key === "Escape") onClose(); };
    window.addEventListener("keydown", handleKeyDown);
    return () => {
      document.body.style.overflow = previousOverflow;
      window.removeEventListener("keydown", handleKeyDown);
    };
  }, [view, onClose]);

  if (!view) return null;
  return (
    <div className="visualizer-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>
      <section className="visualizer-dialog" role="dialog" aria-modal="true" aria-labelledby="visualizer-title">
        <header className="visualizer-header">
          <div><span>{view.eyebrow}</span><h2 id="visualizer-title">{view.title}</h2><p>{view.hint || "Click a chart mark to inspect the maps behind it."}</p></div>
          <button type="button" className="visualizer-close" onClick={onClose} aria-label="Close visualization"><Icon name="close" size={19} /></button>
        </header>
        <div className="visualizer-scroll"><div className="visualizer-stage">{view.content}</div></div>
        <footer className="visualizer-footer"><span>Charts are fully interactive. Use the display controls in the top bar to resize the whole app and score list.</span><button type="button" onClick={onClose}>Done</button></footer>
      </section>
    </div>
  );
}

function PanelHeader({ eyebrow, title, hint, action }) {
  return (
    <div className="panel-header">
      <div><span>{eyebrow}</span><h3>{title}</h3>{hint && <small>{hint}</small>}</div>
      {action && <div className="panel-action">{action}</div>}
    </div>
  );
}
