import { useEffect, useState } from "react";
import { api } from "./api";
import Icon from "./Icons";
import { formatStar } from "./analytics";

export default function ManualScoreModal({ open, threshold, onClose, onImported }) {
  const [value, setValue] = useState("");
  const [ruleset, setRuleset] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState(null);

  useEffect(() => {
    if (open) {
      setValue("");
      setRuleset("");
      setError("");
      setResult(null);
    }
  }, [open]);

  if (!open) return null;

  const submit = async (event) => {
    event.preventDefault();
    setLoading(true);
    setError("");
    setResult(null);
    try {
      const response = await api.importScore(value, ruleset || null);
      setResult(response);
      await onImported?.();
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="modal-backdrop" role="presentation" onMouseDown={(event) => event.target === event.currentTarget && onClose?.()}>
      <section className="modal compact-modal" role="dialog" aria-modal="true" aria-labelledby="manual-score-title">
        <div className="modal-header">
          <div>
            <div className="eyebrow"><Icon name="plus" size={13} /> Backfill a play</div>
            <h2 id="manual-score-title">Add a missed score</h2>
            <p>Use this after a late sync, or whenever a stable play is no longer in recent history.</p>
          </div>
          <button type="button" className="icon-button" onClick={onClose} aria-label="Close"><Icon name="close" /></button>
        </div>

        <form onSubmit={submit}>
          <div className="stable-rule-note">
            <Icon name="check" size={18} />
            <div><strong>Stable scores only</strong><span>The score must have osu!'s stable-only legacy score ID. CL is recorded as its client marker; lazer scores are rejected even when Classic is enabled manually.</span></div>
          </div>
          <label className="field">
            <span>Score URL or ID</span>
            <input
              autoFocus
              value={value}
              onChange={(event) => setValue(event.target.value)}
              placeholder="https://osu.ppy.sh/scores/osu/1234567890"
            />
            <small>Use the full legacy score URL whenever possible; it gives the most reliable mode and score ID.</small>
          </label>
          <label className="field">
            <span>Mode, when the URL does not include it</span>
            <select value={ruleset} onChange={(event) => setRuleset(event.target.value)}>
              <option value="">Detect automatically</option>
              <option value="osu">osu!standard</option>
              <option value="taiko">osu!taiko</option>
              <option value="fruits">osu!catch</option>
              <option value="mania">osu!mania</option>
            </select>
          </label>

          {result?.status === "imported" && (
            <div className="import-result success">
              <Icon name="check" size={22} />
              <div>
                <strong>{result.map_label}</strong>
                <span>
                  {formatStar(result.star_rating)} stars
                  {result.qualifies
                    ? ` - included above your ${formatStar(threshold)} star threshold.`
                    : ` - saved, but below your ${formatStar(threshold)} star threshold.`}
                </span>
              </div>
            </div>
          )}
          {result?.status === "ignored" && (
            <div className="import-result neutral">
              <Icon name="warning" size={22} />
              <div><strong>{result.map_label || "Score not added"}</strong><span>{result.reason}.</span></div>
            </div>
          )}
          {error && <div className="notice notice-error"><Icon name="warning" />{error}</div>}

          <div className="modal-actions">
            <button type="button" className="button button-ghost" onClick={onClose}>Close</button>
            <button type="submit" className="button button-primary" disabled={loading || !value.trim()}>
              {loading ? <span className="spinner" /> : <Icon name="plus" />}
              {loading ? "Verifying stable score..." : "Import stable score"}
            </button>
          </div>
        </form>
      </section>
    </div>
  );
}
