async function parseResponse(response) {
  if (!response.ok) {
    let message = response.statusText || "Request failed";
    try {
      const body = await response.json();
      message = body.detail || body.message || message;
    } catch {
      // Keep the status text.
    }
    throw new Error(message);
  }
  const contentType = response.headers.get("content-type") || "";
  return contentType.includes("application/json") ? response.json() : response.text();
}

async function request(path, options = {}) {
  const response = await fetch(path, {
    ...options,
    headers: {
      ...(options.body ? { "Content-Type": "application/json" } : {}),
      ...(options.headers || {}),
    },
  });
  return parseResponse(response);
}

export const api = {
  app: () => request("/api/app"),
  settings: () => request("/api/settings"),
  saveSettings: (payload) => request("/api/settings", {
    method: "PUT",
    body: JSON.stringify(payload),
  }),
  testSettings: (payload = {}) => request("/api/settings/test", {
    method: "POST",
    body: JSON.stringify(payload),
  }),
  startScan: (kind = "auto", force = false) => request("/api/scan/start", {
    method: "POST",
    body: JSON.stringify({ kind, force }),
  }),
  stopScan: () => request("/api/scan/stop", { method: "POST" }),
  scanStatus: () => request("/api/scan/status"),
  passes: (view = "peaks") => request(`/api/passes?view=${encodeURIComponent(view)}`),
  importScore: (value, ruleset = null) => request("/api/scores/import", {
    method: "POST",
    body: JSON.stringify({ value, ruleset }),
  }),
  resetData: (clearDifficultyCache = false) => request("/api/data/reset", {
    method: "POST",
    body: JSON.stringify({ confirm: true, clear_difficulty_cache: clearDifficultyCache }),
  }),
  saveCsv: (view = "peaks") => request("/api/export/csv", {
    method: "POST",
    body: JSON.stringify({ view }),
  }),
  saveHtml: (content, rows = 0) => request("/api/export/html", {
    method: "POST",
    body: JSON.stringify({ content, rows }),
  }),
  createBackup: () => request("/api/data/backup", { method: "POST" }),
  openExports: () => request("/api/data/open-exports", { method: "POST" }),
  restoreBackup: (file) => request("/api/data/restore", {
    method: "POST",
    body: file,
    headers: {
      "Content-Type": "application/octet-stream",
      "X-Peak-Finder-Filename": encodeURIComponent(file?.name || "backup"),
    },
  }),
};
