import Icon from "./Icons";
import { formatRelative } from "./analytics";

function durationLabel(seconds) {
  if (!Number.isFinite(seconds) || seconds < 0) return "";
  if (seconds < 60) return `${Math.max(1, Math.round(seconds))}s`;
  const minutes = Math.ceil(seconds / 60);
  if (minutes < 60) return `${minutes}m`;
  const hours = Math.floor(minutes / 60);
  const rest = minutes % 60;
  return rest ? `${hours}h ${rest}m` : `${hours}h`;
}

export default function SyncPanel({ appData, onStart, onStop, onManual, compact = false }) {
  const scan = appData?.scan || {};
  const state = appData?.state || {};
  const running = Boolean(scan.running);
  const firstComplete = Boolean(state.first_scan_completed);
  const phaseTotal = Number(scan.phase_total) > 0 ? Number(scan.phase_total) : Number(scan.total) || 0;
  const phaseProcessed = Number(scan.phase_total) > 0 ? Number(scan.phase_processed) || 0 : Number(scan.processed) || 0;
  const pct = phaseTotal ? Math.min(100, Math.round((phaseProcessed / phaseTotal) * 100)) : 0;
  const phaseStart = Number(scan.phase_started_at) || Number(scan.started_at) || 0;
  const elapsed = phaseStart ? Date.now() / 1000 - phaseStart : 0;
  const fallbackRemaining = running && phaseProcessed > 0 && phaseTotal > phaseProcessed
    ? (elapsed / phaseProcessed) * (phaseTotal - phaseProcessed)
    : null;
  const unit = scan.work_unit || "items";
  const apiPacedFallback = running && phaseTotal > phaseProcessed && String(unit).includes("score")
    ? (phaseTotal - phaseProcessed) * 1.01 * 1.15
    : null;
  const serverEstimate = scan.eta_seconds != null && Number(scan.eta_seconds) > 0
    ? Number(scan.eta_seconds)
    : null;
  const clientEstimate = String(unit).includes("score")
    ? Math.max(Number(fallbackRemaining) || 0, Number(apiPacedFallback) || 0) || null
    : fallbackRemaining;
  const remaining = running ? serverEstimate ?? clientEstimate : null;
  const result = scan.result || {};

  return (
    <section className={`sync-card ${compact ? "sync-card-compact" : ""} ${running ? "is-running" : ""}`}>
      <div className="sync-card-content">
        <div className="sync-heading">
          <div className={`sync-icon ${running ? "is-running" : ""}`}><Icon name="sync" size={20} /></div>
          <div>
            <div className="sync-title-row">
              <div className="eyebrow">Library</div>
              <span className={`sync-state ${running ? "live" : ""}`}><span className={`status-dot ${running ? "live" : "done"}`} />{running ? "Updating" : "Ready"}</span>
            </div>
            <h2>{running ? scan.phase || "Updating your library" : firstComplete ? "Your scorebook is up to date" : "Build your scorebook once"}</h2>
            <p>{running ? scan.message || scan.current_map || "Preparing the next step..." : firstComplete ? `Last checked ${formatRelative(state.last_recent_sync_at)}. Future syncs only check recent plays.` : "The first import scans history and caches the work so later checks stay quick."}</p>
          </div>
        </div>

        <div className="sync-actions">
          {!running ? (
            <>
              <button type="button" className="button button-primary" onClick={() => onStart("auto")}><Icon name={firstComplete ? "sync" : "spark"} />{firstComplete ? "Check recent" : "Start import"}</button>
              <button type="button" className="button button-quiet" onClick={onManual}><Icon name="plus" />Missed score</button>
            </>
          ) : (
            <button type="button" className="button button-danger" onClick={onStop}><Icon name="stop" />Stop safely</button>
          )}
        </div>
      </div>

      {(running || scan.last_error || scan.warning) && (
        <div className="sync-progress-area">
          <div className="sync-progress-meta">
            <div>
              <strong>{phaseTotal > 0 ? `${phaseProcessed.toLocaleString()} / ${phaseTotal.toLocaleString()} ${unit}` : "Working through the current phase"}</strong>
              {running && remaining != null && remaining > 0
                ? <span className="eta-readout">about {durationLabel(remaining)} left</span>
                : running && String(unit).includes("score")
                  ? <span className="eta-readout is-learning">calculating a paced ETA...</span>
                  : null}
            </div>
            <div className="sync-progress-numbers">
              {scan.api_requests > 0 && <span>{scan.api_requests.toLocaleString()} requests</span>}
              {running && scan.prefiltered > 0 && <span>{scan.prefiltered.toLocaleString()} avoided</span>}
              {!running && result.scores_imported != null && <span>{result.scores_imported} new</span>}
            </div>
          </div>
          <div className={`progress-track ${running && !phaseTotal ? "indeterminate" : ""}`}><span style={{ width: running && phaseTotal ? `${pct}%` : running ? "38%" : "100%" }} /></div>
          {running && scan.current_map && <div className="current-map">{scan.current_map}</div>}
          {scan.last_error && <div className="notice notice-error"><Icon name="warning" />{scan.last_error}</div>}
          {scan.warning && <div className="notice notice-warning"><Icon name="warning" /><span>{scan.warning}</span><button type="button" onClick={onManual}>Add score</button></div>}
        </div>
      )}

      {firstComplete && !running && (
        <div className="sync-footer"><span>Full history remains cached locally.</span><button type="button" onClick={() => onStart("full", true)}>Refresh full history</button></div>
      )}
    </section>
  );
}
