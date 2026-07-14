import { useEffect, useRef, useState } from "react";
import { api } from "./api";
import Icon from "./Icons";
import { fallbackImage } from "./analytics";

const MODES = [
  ["osu", "osu!standard"],
  ["taiko", "osu!taiko"],
  ["fruits", "osu!catch"],
  ["mania", "osu!mania"],
];

export default function SettingsModal({
  open,
  settings,
  profile,
  firstRun,
  scanRunning,
  onClose,
  onSaved,
  onRebuild,
  onRestored,
}) {
  const [form, setForm] = useState(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [verified, setVerified] = useState(null);
  const [dataBusy, setDataBusy] = useState("");
  const [dataNotice, setDataNotice] = useState(null);
  const restoreInput = useRef(null);

  useEffect(() => {
    if (!open) return;
    setForm({
      osu_client_id: settings?.osu_client_id || "",
      osu_client_secret: "",
      osu_user_id: settings?.osu_user_id || "",
      min_star_rating: settings?.min_star_rating ?? 9,
      rulesets: settings?.rulesets?.length ? settings.rulesets : ["osu"],
      ranked_only: settings?.ranked_only ?? true,
      exclude_no_fail: settings?.exclude_no_fail ?? true,
      exclude_easy: settings?.exclude_easy ?? false,
      exclude_half_time: settings?.exclude_half_time ?? false,
      fast_prefilter: settings?.fast_prefilter ?? true,
    });
    setError("");
    setVerified(null);
  }, [open, settings]);

  useEffect(() => {
    if (!open) setDataNotice(null);
  }, [open]);

  if (!open || !form) return null;

  const set = (key, value) => setForm((current) => ({ ...current, [key]: value }));
  const toggleMode = (mode) => {
    const active = form.rulesets.includes(mode);
    if (active && form.rulesets.length === 1) return;
    set("rulesets", active ? form.rulesets.filter((item) => item !== mode) : [...form.rulesets, mode]);
  };

  const submit = async (event) => {
    event.preventDefault();
    setSaving(true);
    setError("");
    setVerified(null);
    try {
      if (!form.osu_client_id.trim() || !form.osu_user_id.trim()) {
        throw new Error("Client ID and user ID are required.");
      }
      if (!settings?.client_secret_set && !form.osu_client_secret.trim()) {
        throw new Error("Client secret is required for the first setup.");
      }
      const payload = {
        ...form,
        min_star_rating: Number(form.min_star_rating),
      };
      if (!payload.osu_client_secret.trim()) delete payload.osu_client_secret;
      await api.saveSettings(payload);
      const result = await api.testSettings({});
      setVerified(result.profile);
      await onSaved?.();
      if (!firstRun) window.setTimeout(onClose, 650);
    } catch (err) {
      setError(err.message);
    } finally {
      setSaving(false);
    }
  };

  const exportBackup = async () => {
    setDataBusy("export");
    setDataNotice(null);
    try {
      const result = await api.createBackup();
      setDataNotice({
        type: "success",
        text: `Backup saved to ${result.path}`,
        canOpen: Boolean(result.saved_to_downloads),
      });
    } catch (err) {
      setDataNotice({ type: "error", text: err.message });
    } finally {
      setDataBusy("");
    }
  };

  const openExports = async () => {
    setDataBusy("open");
    try {
      await api.openExports();
    } catch (err) {
      setDataNotice({ type: "error", text: err.message, canOpen: false });
    } finally {
      setDataBusy("");
    }
  };

  const selectRestoreFile = () => {
    if (scanRunning || dataBusy) return;
    restoreInput.current?.click();
  };

  const restoreBackup = async (event) => {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    const confirmed = window.confirm(
      "Restore this Peak Finder data file? Your current local library and settings will be replaced."
    );
    if (!confirmed) return;

    setDataBusy("restore");
    setDataNotice(null);
    try {
      const result = await api.restoreBackup(file);
      setDataNotice({
        type: "success",
        text: `Restored ${result.scores.toLocaleString()} scores, ${result.beatmaps.toLocaleString()} maps, and ${result.difficulty_cache.toLocaleString()} cached difficulty calculations.`,
      });
      await onRestored?.(result);
    } catch (err) {
      setDataNotice({ type: "error", text: err.message });
    } finally {
      setDataBusy("");
    }
  };

  return (
    <div className="modal-backdrop" role="presentation" onMouseDown={(event) => {
      if (event.target === event.currentTarget && !firstRun) onClose?.();
    }}>
      <section className="modal settings-modal" role="dialog" aria-modal="true" aria-labelledby="settings-title">
        <div className="modal-header">
          <div>
            <div className="eyebrow"><Icon name="settings" size={13} /> {firstRun ? "One-time setup" : "Preferences"}</div>
            <h2 id="settings-title">{firstRun ? "Connect your osu! account" : "Peak Finder settings"}</h2>
            <p>{firstRun ? "Your credentials and score database stay on this computer." : "Change the account, difficulty rules, or stable library scope."}</p>
          </div>
          {!firstRun && <button type="button" className="icon-button" onClick={onClose} aria-label="Close"><Icon name="close" /></button>}
        </div>

        {firstRun && (
          <div className="restore-first-run">
            <div className="restore-first-run-icon"><Icon name="upload" /></div>
            <div>
              <strong>Already have Peak Finder data?</strong>
              <p>Restore a Peak Finder backup or database from another installation so you do not scan your full history again.</p>
            </div>
            <button type="button" className="button button-secondary compact" onClick={selectRestoreFile} disabled={Boolean(dataBusy) || scanRunning}>
              {dataBusy === "restore" ? <span className="spinner spinner-light" /> : <Icon name="upload" size={16} />}
              Restore data
            </button>
          </div>
        )}

        <form onSubmit={submit}>
          <div className="setup-callout">
            <div className="setup-callout-icon"><Icon name="spark" /></div>
            <div>
              <strong>Create a personal OAuth client</strong>
              <p>On your osu! account settings page, create an OAuth application. A callback URL is not needed for this local app.</p>
              <a href="https://osu.ppy.sh/home/account/edit" target="_blank" rel="noreferrer">
                Open osu! account settings <Icon name="external" size={15} />
              </a>
            </div>
          </div>

          <div className="stable-policy-setting">
            <div className="stable-policy-setting-icon"><Icon name="check" /></div>
            <div>
              <strong>Verified osu!stable only</strong>
              <p>This is a fixed rule. osu!'s legacy score ID proves the play came from stable; CL is normalized as the client marker. Lazer scores never enter the library.</p>
            </div>
            <span>Required</span>
          </div>

          <div className="form-grid two-columns">
            <label className="field">
              <span>Client ID</span>
              <input value={form.osu_client_id} onChange={(event) => set("osu_client_id", event.target.value)} inputMode="numeric" placeholder="12345" />
            </label>
            <label className="field">
              <span>Client secret</span>
              <input
                value={form.osu_client_secret}
                onChange={(event) => set("osu_client_secret", event.target.value)}
                type="password"
                placeholder={settings?.client_secret_set ? "Leave blank to keep saved secret" : "Paste client secret"}
              />
            </label>
            <label className="field">
              <span>osu! user ID</span>
              <input value={form.osu_user_id} onChange={(event) => set("osu_user_id", event.target.value)} inputMode="numeric" placeholder="The number in your profile URL" />
              <small>Use the numeric ID, not the username.</small>
            </label>
            <label className="field">
              <span>Minimum star rating</span>
              <div className="input-with-suffix">
                <input value={form.min_star_rating} onChange={(event) => set("min_star_rating", event.target.value)} type="number" step="0.1" min="0" max="20" />
                <i>stars</i>
              </div>
              <small>Lowering this later may require a full history refresh.</small>
            </label>
          </div>

          <fieldset className="mode-fieldset">
            <legend>Game modes to track</legend>
            <div className="mode-picker">
              {MODES.map(([value, label]) => (
                <button
                  type="button"
                  key={value}
                  className={form.rulesets.includes(value) ? "is-selected" : ""}
                  onClick={() => toggleMode(value)}
                >
                  <span className="check-box">{form.rulesets.includes(value) && <Icon name="check" size={14} />}</span>
                  {label}
                </button>
              ))}
            </div>
          </fieldset>

          <div className="toggle-list">
            <label className="toggle-row">
              <div><strong>Ranked maps only</strong><span>Hide loved, qualified, pending, approved, and graveyard maps.</span></div>
              <input type="checkbox" checked={form.ranked_only} onChange={(event) => set("ranked_only", event.target.checked)} />
            </label>
            <label className="toggle-row">
              <div><strong>Exclude No Fail</strong><span>NF plays are saved out of the peak calculation.</span></div>
              <input type="checkbox" checked={form.exclude_no_fail} onChange={(event) => set("exclude_no_fail", event.target.checked)} />
            </label>
            <label className="toggle-row">
              <div><strong>Exclude Easy</strong><span>Hide EZ plays independently without changing NF or HT.</span></div>
              <input type="checkbox" checked={form.exclude_easy} onChange={(event) => set("exclude_easy", event.target.checked)} />
            </label>
            <label className="toggle-row">
              <div><strong>Exclude Half Time</strong><span>Hide HT plays independently without changing NF or EZ.</span></div>
              <input type="checkbox" checked={form.exclude_half_time} onChange={(event) => set("exclude_half_time", event.target.checked)} />
            </label>
            <label className="toggle-row">
              <div>
                <strong>Practical low-star skip</strong>
                <span>Speeds up full-history imports by skipping maps whose known base rating is far below your target. At 9★, the base-map floor is 3.50★. Turn this off before rebuilding for a fully exhaustive edge-case scan.</span>
              </div>
              <input type="checkbox" checked={form.fast_prefilter} onChange={(event) => set("fast_prefilter", event.target.checked)} />
            </label>
          </div>

          {profile && !verified && (
            <div className="connected-user">
              <img src={profile.avatar_url || ""} alt="" onError={fallbackImage} />
              <div><span>Currently connected</span><strong>{profile.username}</strong></div>
            </div>
          )}
          {verified && (
            <div className="notice notice-success"><Icon name="check" />Connected as {verified.username}. Settings saved.</div>
          )}
          {error && <div className="notice notice-error"><Icon name="warning" />{error}</div>}

          <div className="modal-actions">
            {!firstRun && <button type="button" className="button button-ghost" onClick={onClose}>Cancel</button>}
            <button type="submit" className="button button-primary" disabled={saving || Boolean(dataBusy)}>
              {saving ? <span className="spinner" /> : <Icon name="check" />}
              {saving ? "Verifying..." : firstRun ? "Save and connect" : "Save changes"}
            </button>
          </div>
        </form>

        <input
          ref={restoreInput}
          type="file"
          className="visually-hidden"
          accept=".pfbackup,.peakfinder-backup,.db,.zip,application/zip,application/octet-stream"
          onChange={restoreBackup}
        />

        <div className="data-tools">
          <div className="data-tools-copy">
            <div className="data-tools-icon"><Icon name="download" /></div>
            <div>
              <strong>Data backup & transfer</strong>
              <span>Export scores, scan progress, settings, and the star cache for safekeeping or transfer. OAuth secrets are excluded.</span>
            </div>
          </div>
          <div className="data-tools-actions">
            {!firstRun && (
              <button type="button" className="button button-secondary compact" onClick={exportBackup} disabled={Boolean(dataBusy) || scanRunning}>
                {dataBusy === "export" ? <span className="spinner spinner-light" /> : <Icon name="download" size={16} />}
                {dataBusy === "export" ? "Saving..." : "Export backup"}
              </button>
            )}
            {!firstRun && (
              <button type="button" className="button button-secondary compact" onClick={selectRestoreFile} disabled={Boolean(dataBusy) || scanRunning}>
                {dataBusy === "restore" ? <span className="spinner spinner-light" /> : <Icon name="upload" size={16} />}
                Restore
              </button>
            )}
            {!firstRun && (
              <button type="button" className="button button-secondary compact" onClick={openExports} disabled={Boolean(dataBusy)}>
                <Icon name="folder" size={16} />
                Open Downloads
              </button>
            )}
          </div>
          {scanRunning && <div className="data-tools-note">Stop the current scan before exporting or restoring data.</div>}
          {dataNotice && (
            <div className={`data-tools-notice ${dataNotice.type}`} role="status">
              <Icon name={dataNotice.type === "success" ? "check" : "warning"} size={15} />
              <span>{dataNotice.text}</span>
              {dataNotice.canOpen && (
                <button type="button" onClick={openExports}>Open folder</button>
              )}
            </div>
          )}
          <div className="portable-build-setting">
            <div className="portable-build-icon"><Icon name="portable" /></div>
            <div><strong>Portable Windows EXE</strong><span>Double-click <code>build_portable_exe.bat</code> in the app folder. The finished <code>dist\PeakFinder-Portable.exe</code> runs without <code>run.bat</code> and keeps its data in a movable <code>PeakFinderData</code> folder beside it.</span></div>
          </div>
        </div>

        {!firstRun && (
          <div className="danger-zone">
            <div><strong>Rebuild the local library</strong><span>Re-import stable play history while keeping cached difficulty calculations.</span></div>
            <button type="button" onClick={onRebuild}>Rebuild</button>
          </div>
        )}
      </section>
    </div>
  );
}
