# Peak Finder

**Release: 1.0.0**

Peak Finder is a local desktop-style app for finding, tracking, and exploring your hardest verified **osu!stable** passes. It performs one resumable full-history import, checks only recent plays during normal use, and lets you add a missed score by URL or score ID.

The default view tracks ranked, passed scores at **9.0 stars or higher**. The threshold, game modes, ranked-only rule, practical history prefilter, and separate NF, EZ, and HT exclusions are configurable in Settings.

Visible star ratings are always floored to one decimal place. For example, `10.97` is shown as `10.9`. The exact value is still stored and used for filtering, sorting, peak selection, and calculations.

## Features

- Verified osu!stable-only score library using the API's legacy score ID as proof.
- One resumable history import followed by fast recent-play checks.
- Manual score backfill for plays that have fallen out of recent history.
- Persistent difficulty cache keyed by beatmap, ruleset, and exact mod settings.
- Stable letter-grade reconstruction instead of displaying the API's lazer grade.
- Separate NF, EZ, and HT exclusion controls.
- Home, Scores, and Insights views with interactive visualizations.
- Click chart bars, points, segments, dates, grades, modes, mods, and artists to inspect their maps.
- Dedicated score details for a one-score chart selection and a richer drawer for multi-score selections.
- Sorting by star rating, date, PP, accuracy, stable rank, or map name.
- Light and dark mode, seven accent palettes, density controls, background choices, wide canvas, fullscreen, and whole-app scaling.
- CSV export, standalone interactive HTML reports, and portable `.pfbackup` files.
- Windows portable-EXE builder.
- Built-in first-launch tutorial with a remembered "Do not show on startup" option and a permanent Help button.

## Stable-only rules

Peak Finder accepts a score only when the osu! API returns a non-null `legacy_score_id`. That is the client proof used throughout imports, recent checks, manual backfills, charts, exports, and backups.

Classic (`CL`) by itself is not treated as proof because a lazer player can select Classic manually. Verified stable scores keep a normalized CL marker, while unverified lazer scores are rejected.

CL stays in raw mod data and difficulty-cache keys, but it is hidden from gameplay-mod summaries so combinations such as HD, HR, DT, and HDDT remain readable.

## Windows quick start

### Requirements

- Windows 10 or Windows 11
- Python 3.11 or newer
- Internet access for setup and osu! API requests

During Python installation, enable **Add Python to PATH**.

### Install and run

1. Download and extract the complete project. Do not run it from inside the ZIP preview.
2. Double-click `setup.bat` once.
3. Double-click `run.bat` whenever you want to start Peak Finder.
4. Complete Settings with your osu! OAuth client ID, client secret, numeric user ID, tracked modes, and star threshold.
5. Click **Start first import** once.
6. Use **Check recent plays** for normal daily updates.
7. Use **Add missed score** when a score is too old for the recent feed.

The production frontend is included in `frontend/dist`, so ordinary setup does not require Node.js.

Peak Finder opens in a native window when WebView2 is available and falls back to the default browser when needed. Both modes run locally and use the same database.

## Build a portable Windows EXE

On a Windows computer with Python 3.11 or newer, double-click:

```text
build_portable_exe.bat
```

The finished executable is created at:

```text
dist\PeakFinder-Portable.exe
```

The finished EXE does not require Python, Node.js, `run.bat`, or the source folder on the computer where it is used.

After its first launch, it creates:

```text
PeakFinderData\
```

Keep these together when moving the portable app:

```text
PeakFinder-Portable.exe
PeakFinderData\
```

The repository includes prebuilt frontend assets, so the portable builder normally does not need Node.js. A native Windows executable must be built on Windows. See `PORTABLE-EXE.txt` for details.

The non-portable builder `build_standalone.bat` creates `dist\PeakFinder.exe` and stores its data in the normal Windows application-data location.

## First import and daily use

The first import is the only broad history scan. Results, map checkpoints, and difficulty calculations are saved as work completes.

- **Stop safely** finishes the current request or map checkpoint and keeps completed work.
- Starting the import again reuses completed checkpoints and cached difficulty results.
- The fast planning stage and slower individual-score stage use separate progress estimates.
- During the individual-score stage, the ETA is based on the remaining API-paced score checks rather than the earlier batch speed.
- After the first import, **Check recent plays** only reads scores newer than the previous successful sync, with a small overlap to protect boundary cases.

The final one-by-one phase can still take a long time for very large histories because API requests are paced. The app reduces that work with a stable-pass index, saved playcounts, cached difficulty results, and an optional practical low-star prefilter.

## Practical low-star prefilter

When enabled, the history planner can skip maps whose known base or cached rating is far below the selected target. At the default 9.0-star target, the practical floor is 3.50 stars. Unknown converted-mode ratings are still checked.

This is a performance heuristic, not a universal mathematical guarantee for every unusual map, conversion, and mod stack. Disable it and use **Rebuild library** when complete exhaustiveness matters more than import time.

## Stable letter grades

The osu! API's modern `rank` value follows lazer grading criteria. Peak Finder derives the displayed stable grade from saved score statistics:

- osu!standard and taiko use stable hit-result rules;
- catch and mania use their stable accuracy thresholds;
- hidden-style silver S and SS variants are supported.

If the required hit statistics are unavailable, Peak Finder shows `?` rather than presenting a lazer grade as a stable grade.

## Data views

### Home

- Current highest stable pass
- Score, map, average-SR, and activity summaries
- Difficulty distribution
- Personal-record progression
- Mode and stable-rank breakdowns
- Recent-score shelf
- Monthly activity and top-PP scores
- One-click interactive HTML report export

### Scores

- One peak per map or all qualifying scores
- Search by artist, title, difficulty, or map text
- Mode, mod, stable-rank, and star-range filters
- Sort by SR, date, PP, accuracy, rank, or map name
- Table and card layouts
- Page sizes from 25 to 200 rows
- Direct score links
- Backend-written CSV export

### Insights

- Sixteen-week activity calendar
- Twelve-month activity bars
- Accuracy-versus-SR scatter plot
- SR-versus-PP scatter plot
- Accuracy, PP, grade, mode, mod, artist, weekday, and hour distributions
- Personal-record milestones
- Highest-PP and hardest-score views

Clicking a meaningful chart mark opens the exact saved score or scores represented by that selection.

## Display customization

The display controls include:

- 85%, 100%, 115%, or 130% whole-app scale;
- focused or wide canvas;
- compact or comfortable density;
- plain, dotted, or glow background;
- Rose, Violet, Sky, Mint, Peach, Amber, or Aqua accent;
- light or dark mode;
- fullscreen layout with live responsive reflow.

These preferences are stored locally and do not change score data.

## Exports and backups

### CSV

The Scores view writes a timestamped CSV through the backend and reports the exact saved path. It contains both:

```text
star_rating
star_rating_exact
```

The first is the floored display value. The second is the original exact value.

### Interactive HTML report

Home can export one self-contained HTML file with summary cards, interactive visualizations, embedded score data, chart click-through, and a light/dark toggle. It opens in a browser without Peak Finder, Python, or a local server.

### Portable backup

Settings can export one `.pfbackup` file containing scores, beatmaps, settings, scan progress, and the difficulty cache. The OAuth client secret is excluded from the backup.

CSV and HTML reports can contain account-linkable score IDs and play history. Treat them as personal exports.

## Local data and privacy

Peak Finder is local-first. It has no separate Peak Finder cloud service. Network requests are made to osu!'s OAuth/API endpoints and osu!-hosted image URLs used by the interface.

Typical database locations:

- Windows normal run and non-portable EXE: `%LOCALAPPDATA%\PeakFinder\peak_finder.db`
- Windows portable EXE: `PeakFinderData\peak_finder.db` beside the EXE
- macOS packaged app: `~/Library/Application Support/PeakFinder/peak_finder.db`
- Linux packaged app: `~/.local/share/peak-finder/peak_finder.db`
- macOS/Linux source checkout: `backend/data/peak_finder.db`

The database can contain your osu! user ID, score history, settings, OAuth client ID, and OAuth client secret. The secret is stored locally but is not currently protected by the operating-system keychain. Protect the database as you would any credential-bearing file.

Do not commit or publish local databases, `.env` files, backups, CSV files, HTML reports, or the `PeakFinderData` folder.

## macOS and Linux source run

```sh
chmod +x setup.sh run.sh
./setup.sh
./run.sh
```

Build a local standalone executable with:

```sh
./build_standalone.sh
```

PyInstaller builds are platform-specific. Build on the operating system where the executable will run.

## Developer setup

### Backend

```sh
python3 -m venv backend/.venv
backend/.venv/bin/python -m pip install -r backend/requirements.txt
backend/.venv/bin/python -m backend.launcher
```

### Frontend

```sh
cd frontend
npm ci
npm run dev
```

### Validation

```sh
cd frontend
npm run lint
npm run build
cd ..
python3 -m unittest discover -s tests -v
```

The repository intentionally tracks `frontend/dist` so end users and the portable builder can run without installing Node.js. Rebuild and commit those assets whenever frontend source changes.

## Project layout

```text
backend/                 FastAPI backend, database, scanner, osu! API client
frontend/src/            React interface source
frontend/dist/           Prebuilt production interface
assets/                  Application icon
setup.bat / run.bat      Normal Windows setup and launcher
build_portable_exe.bat   Portable Windows EXE builder
peak_finder_portable.spec PyInstaller portable build definition
tests/                   Backend regression tests
```

## Troubleshooting

### Python was not found

Reinstall Python 3.11 or newer with **Add Python to PATH** enabled. Open a new Command Prompt and verify:

```bat
py --version
```

### CSV or HTML export did not appear

Use the exact path shown in the success message or click **Open folder**. Peak Finder normally writes to Downloads. If Downloads is not writable, it falls back to the app's local `exports` folder and reports that location.

### The first import is slow

Leave the practical low-star prefilter enabled, allow the stable-pass planning stage to finish, and use safe stop/resume when needed. The individual-score phase is intentionally API-paced and can take hours for large histories.

### A play is missing from recent history

Use **Add missed score** with the score URL or score ID.

### A score is rejected as not stable

The API payload did not contain a legacy score ID. Peak Finder rejects the score even when Classic was selected in lazer.

### A settings change requests a history refresh

The change allows data that may not have been imported previously, such as adding a mode, lowering the threshold into a skipped range, disabling the practical prefilter, or allowing NF, EZ, or HT scores that were previously excluded. Use **Refresh stable history**; cached difficulty calculations are retained.

### The native window does not open

The launcher falls back to the default browser and continues to run locally on an automatically selected localhost port.

## Release history

`1.0.0` is the first public release of Peak Finder.
