import { useEffect, useMemo, useRef, useState } from "react";
import Icon from "./Icons";

const STEPS = [
  {
    eyebrow: "Welcome",
    title: "Your stable scorebook, explained",
    description: "Peak Finder keeps verified osu!stable plays local, then turns them into a score library you can actually explore.",
    icon: "help",
    features: [
      ["home", "Home", "Your peak, recent plays, and the most useful charts."],
      ["list", "Scores", "Search, filter, sort, resize, and export the full list."],
      ["calendar", "Insights", "See when, how, and at what difficulty you perform best."],
    ],
  },
  {
    eyebrow: "The fast workflow",
    title: "One full import, quick checks after that",
    description: "The first import builds and caches your history. Normal use is just Check recent. A missed score can be pasted in by URL or ID.",
    icon: "sync",
    features: [
      ["spark", "First import", "Scans history once and saves each completed map as it goes."],
      ["sync", "Check recent", "Only checks plays newer than the last successful sync."],
      ["plus", "Missed score", "Backfill a stable play that fell outside recent history."],
    ],
  },
  {
    eyebrow: "Interactive charts",
    title: "Every mark can lead back to a score",
    description: "Click a bar, dot, day, rank, or segment. One result opens its full score card immediately; multiple results open a detailed map drawer.",
    icon: "chart",
    features: [
      ["expand", "Expand", "Open any visualization in a larger, responsive view."],
      ["search", "Inspect", "See the exact maps represented by a chart slice."],
      ["arrow", "Continue", "Carry a chart selection into Score Explorer."],
    ],
  },
  {
    eyebrow: "Make it yours",
    title: "The whole app adapts to your screen",
    description: "Use the display menu for app-wide sizing, spacing, canvas width, and fullscreen. Accent colors and light or dark mode are saved automatically.",
    icon: "palette",
    features: [
      ["zoomIn", "App size", "Resize the score list, tables, controls, cards, and text together."],
      ["fullscreen", "Fullscreen", "Use the entire monitor; charts and grids reflow as the window changes."],
      ["palette", "Appearance", "Choose an accent, background treatment, and light or dark mode."],
    ],
  },
  {
    eyebrow: "Keep and share your work",
    title: "Reports, backups, and a portable EXE",
    description: "Export an interactive HTML report, a CSV, or a complete backup. Windows users can build one portable EXE with the included build script.",
    icon: "download",
    features: [
      ["chart", "HTML report", "A standalone browser report with clickable graphics and embedded score data."],
      ["download", "Backup", "Move scores, settings, progress, and the difficulty cache between computers or installations."],
      ["portable", "Portable EXE", "Run build_portable_exe.bat once; move the EXE and its PeakFinderData folder together."],
    ],
  },
  {
    eyebrow: "Tracking rules",
    title: "Stable grades and independent mod filters",
    description: "Ranks are recalculated using stable grading rather than the API's lazer grade. NF, EZ, and HT can each be excluded independently in Settings.",
    icon: "check",
    features: [
      ["check", "Stable-only proof", "A legacy score ID is required before a play enters the library."],
      ["rank", "Stable grades", "osu! and taiko use hit counts; catch and mania use stable accuracy thresholds."],
      ["settings", "Separate filters", "Turn No Fail, Easy, and Half Time exclusion on or off one at a time."],
    ],
  },
];

export default function HelpTour({ open, onClose }) {
  const [step, setStep] = useState(0);
  const [dontShowAgain, setDontShowAgain] = useState(false);
  const dontShowRef = useRef(false);
  const current = useMemo(() => STEPS[step], [step]);

  useEffect(() => { dontShowRef.current = dontShowAgain; }, [dontShowAgain]);

  useEffect(() => {
    if (!open) return undefined;
    setStep(0);
    const suppressed = window.localStorage.getItem("peak-finder-help-hidden") === "1";
    setDontShowAgain(suppressed);
    dontShowRef.current = suppressed;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const onKey = (event) => {
      if (event.key === "Escape") onClose?.({ dontShowAgain: dontShowRef.current });
      if (event.key === "ArrowRight") setStep((value) => Math.min(STEPS.length - 1, value + 1));
      if (event.key === "ArrowLeft") setStep((value) => Math.max(0, value - 1));
    };
    window.addEventListener("keydown", onKey);
    return () => {
      document.body.style.overflow = previousOverflow;
      window.removeEventListener("keydown", onKey);
    };
  }, [open, onClose]);

  if (!open) return null;

  const finish = () => onClose?.({ dontShowAgain });

  return (
    <div className="help-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) finish(); }}>
      <section className="help-dialog" role="dialog" aria-modal="true" aria-labelledby="help-title">
        <aside className="help-rail">
          <div className="help-rail-brand"><span>PF</span><div><strong>Quick tour</strong><small>Peak Finder 1.0</small></div></div>
          <nav aria-label="Tutorial steps">
            {STEPS.map((item, index) => (
              <button type="button" key={item.title} className={index === step ? "active" : ""} onClick={() => setStep(index)}>
                <span>{index + 1}</span><div><strong>{item.eyebrow}</strong><small>{item.title}</small></div>
              </button>
            ))}
          </nav>
        </aside>

        <div className="help-main">
          <header className="help-header">
            <div className="help-step-icon"><Icon name={current.icon} size={26} /></div>
            <button type="button" className="icon-button" onClick={finish} aria-label="Close help"><Icon name="close" /></button>
          </header>

          <div className="help-content">
            <div className="eyebrow">{current.eyebrow} · {step + 1} of {STEPS.length}</div>
            <h2 id="help-title">{current.title}</h2>
            <p>{current.description}</p>
            <div className="help-feature-grid">
              {current.features.map(([icon, title, copy]) => (
                <article key={title}>
                  <div><Icon name={icon} size={20} /></div>
                  <strong>{title}</strong>
                  <span>{copy}</span>
                </article>
              ))}
            </div>
            {step === 4 && (
              <div className="help-portable-note">
                <Icon name="portable" size={22} />
                <div><strong>Portable Windows build</strong><span>Double-click <code>build_portable_exe.bat</code>. The finished file appears at <code>dist\PeakFinder-Portable.exe</code>; no <code>run.bat</code> is needed afterward.</span></div>
              </div>
            )}
          </div>

          <footer className="help-footer">
            <label className="help-dismiss-choice">
              <input type="checkbox" checked={dontShowAgain} onChange={(event) => setDontShowAgain(event.target.checked)} />
              <span><strong>Don&apos;t show this guide on startup</strong><small>You can always reopen it with the Help button.</small></span>
            </label>
            <div className="help-footer-actions">
              <button type="button" className="button button-ghost" disabled={step === 0} onClick={() => setStep((value) => value - 1)}>Back</button>
              {step < STEPS.length - 1 ? (
                <button type="button" className="button button-primary" onClick={() => setStep((value) => value + 1)}>Next <Icon name="arrow" size={15} /></button>
              ) : (
                <button type="button" className="button button-primary" onClick={finish}><Icon name="check" size={15} /> Start exploring</button>
              )}
            </div>
          </footer>
        </div>
      </section>
    </div>
  );
}
