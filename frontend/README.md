# Peak Finder UI 1.0.0

React/Vite frontend served by the same local FastAPI process as Peak Finder. Node.js is needed only for frontend development or rebuilding the bundled production assets.

```sh
npm ci
npm run lint
npm run build
```

## Interface capabilities

- responsive layout from mobile through ultrawide monitors;
- persistent light/dark mode, seven accent palettes, focused/wide canvas, density, and background controls;
- whole-app 85%, 100%, 115%, and 130% sizing;
- star ratings floored to one decimal while exact backend values remain available;
- stable-grade badges that do not present the API's lazer grade as a stable grade;
- clickable chart aggregates, points, highlights, ranks, dates, and milestones;
- dedicated single-score details and a rich multi-score visualization drawer;
- data-driven scatter domains, clipping, trend and threshold lines, chart summaries, and large interactive samples;
- first-launch tutorial with a remembered startup preference and permanent Help button;
- portable HTML visual reports with inline data and scripts;
- independent NF, EZ, and HT exclusion controls;
- portable-EXE build guidance inside Settings and the tutorial;
- neutral wordmark, favicon, and inline icons with no mascot or external font dependency.

The UI displays backend-provided scan phases, work counts, and individual-score ETA. Stable eligibility, CL normalization, stable-rank derivation, history scanning, recent sync, manual score import, CSV/HTML writes, and backup/restore remain backend responsibilities.

`frontend/dist` is intentionally committed so end users and the portable Windows builder can run without Node.js. Rebuild it after changing `frontend/src`.
