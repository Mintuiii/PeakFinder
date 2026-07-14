export function fallbackImage(event) {
  const image = event.currentTarget;
  if (image.dataset.fallbackApplied) {
    image.style.visibility = "hidden";
    return;
  }
  image.dataset.fallbackApplied = "true";
  image.src = "/favicon.svg";
  image.classList.add("fallback-image");
}

export const CLASSIC_MOD = "CL";

export function floorStar(value) {
  const number = Number(value);
  if (!Number.isFinite(number)) return null;
  return Math.floor((number + 1e-9) * 10) / 10;
}

export function formatStar(value, suffix = "") {
  const floored = floorStar(value);
  return floored == null ? "-" : `${floored.toFixed(1)}${suffix}`;
}

export function rankIsStable(score = {}) {
  return String(score.rank_source || "").startsWith("stable-");
}

export function displayRank(score = {}) {
  return rankIsStable(score) && score.rank_grade ? score.rank_grade : "?";
}

export const MODE_LABELS = {
  osu: "osu!",
  taiko: "taiko",
  fruits: "catch",
  mania: "mania",
};

export function scoreIdentity(score = {}) {
  if (score.score_key) return String(score.score_key);
  const scoreId = score.score_id ?? "none";
  return `${score.ruleset || "osu"}:${scoreId}:${score.beatmap_id || "map"}:${score.ended_at || "date"}`;
}

export function modAcronyms(mods = []) {
  return mods
    .map((mod) => (typeof mod === "string" ? mod : mod?.acronym))
    .filter(Boolean);
}

export function gameplayModAcronyms(mods = []) {
  return modAcronyms(mods).filter((value) => value !== CLASSIC_MOD);
}

export function modLabel(mods = []) {
  const values = gameplayModAcronyms(mods);
  return values.length ? values.join("+") : "NM";
}

export function safeDate(value) {
  const date = value ? new Date(value) : null;
  return date && !Number.isNaN(date.getTime()) ? date : null;
}

export function formatDate(value, options = {}) {
  const date = safeDate(value);
  if (!date) return "Unknown date";
  return new Intl.DateTimeFormat(undefined, {
    month: "short",
    day: "numeric",
    year: options.year === false ? undefined : "numeric",
    ...options,
  }).format(date);
}

export function formatRelative(value) {
  const date = safeDate(value);
  if (!date) return "Never";
  const seconds = Math.round((date.getTime() - Date.now()) / 1000);
  const divisions = [
    [60, "second"],
    [60, "minute"],
    [24, "hour"],
    [7, "day"],
    [4.345, "week"],
    [12, "month"],
    [Infinity, "year"],
  ];
  let valueInUnit = seconds;
  for (const [amount, unit] of divisions) {
    if (Math.abs(valueInUnit) < amount) {
      return new Intl.RelativeTimeFormat(undefined, { numeric: "auto" }).format(
        Math.round(valueInUnit),
        unit,
      );
    }
    valueInUnit /= amount;
  }
  return "Recently";
}

function dateKey(date) {
  return [
    date.getFullYear(),
    String(date.getMonth() + 1).padStart(2, "0"),
    String(date.getDate()).padStart(2, "0"),
  ].join("-");
}

function monthKey(date) {
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}`;
}

function withScores(label, scores) {
  return { label, count: scores.length, scores };
}

export function buildAnalytics(scores = [], threshold = 9) {
  const normalized = scores.map((score) => ({
    ...score,
    _date: safeDate(score.ended_at),
    _sr: Number(score.star_rating) || 0,
    _pp: score.pp == null ? null : Number(score.pp),
    _accuracy: score.accuracy == null ? null : Number(score.accuracy) * 100,
  }));
  const dated = normalized
    .filter((score) => score._date)
    .sort((a, b) => a._date - b._date);

  const maxSr = Math.max(threshold, ...normalized.map((score) => score._sr));
  const start = Math.floor(threshold * 2) / 2;
  const requestedBins = Math.max(6, Math.ceil((maxSr - start) / 0.5) + 1);
  const step = requestedBins > 10 ? 1 : 0.5;
  const binCount = Math.min(10, Math.max(6, Math.ceil((maxSr - start) / step) + 1));
  const distribution = Array.from({ length: binCount }, (_, index) => {
    const min = start + index * step;
    const max = index === binCount - 1 ? Infinity : min + step;
    return {
      min,
      max,
      label: max === Infinity ? `${min.toFixed(1)}+` : `${min.toFixed(1)}-${max.toFixed(1)}`,
      count: 0,
      scores: [],
    };
  });
  for (const score of normalized) {
    const index = Math.min(binCount - 1, Math.max(0, Math.floor((score._sr - start) / step)));
    distribution[index].count += 1;
    distribution[index].scores.push(score);
  }

  const records = [];
  let record = 0;
  for (const score of dated) {
    if (score._sr > record) {
      record = score._sr;
      records.push({
        date: score._date,
        value: record,
        title: `${score.artist} - ${score.title}`,
        score,
        scores: [score],
      });
    }
  }

  const countBy = (getter) => {
    const map = new Map();
    for (const score of normalized) {
      const key = getter(score) || "Unknown";
      const rows = map.get(key) || [];
      rows.push(score);
      map.set(key, rows);
    }
    return [...map.entries()]
      .map(([label, rows]) => withScores(label, rows))
      .sort((a, b) => b.count - a.count || String(a.label).localeCompare(String(b.label)));
  };

  const mods = countBy((score) => modLabel(score.mods)).slice(0, 8);
  const modes = countBy((score) => MODE_LABELS[score.ruleset] || score.ruleset);
  const ranks = countBy((score) => displayRank(score));
  const artists = countBy((score) => score.artist || "Unknown artist").slice(0, 8);

  const calendarCounts = new Map();
  for (const score of dated) {
    const key = dateKey(score._date);
    const current = calendarCounts.get(key) || { count: 0, max: 0, scores: [] };
    current.count += 1;
    current.max = Math.max(current.max, score._sr);
    current.scores.push(score);
    calendarCounts.set(key, current);
  }

  const today = new Date();
  today.setHours(0, 0, 0, 0);
  const startDate = new Date(today);
  startDate.setDate(startDate.getDate() - startDate.getDay() - (15 * 7));
  const calendar = Array.from({ length: 16 * 7 }, (_, index) => {
    const date = new Date(startDate);
    date.setDate(startDate.getDate() + index);
    const key = dateKey(date);
    const future = date > today;
    return {
      key,
      date,
      ...(future ? { count: 0, max: 0, scores: [], future: true } : (calendarCounts.get(key) || { count: 0, max: 0, scores: [] })),
    };
  });

  const weekdays = Array.from({ length: 7 }, (_, index) => ({
    label: ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"][index],
    count: 0,
    scores: [],
  }));
  const hours = Array.from({ length: 24 }, (_, index) => ({ label: index, count: 0, scores: [] }));
  for (const score of dated) {
    weekdays[score._date.getDay()].count += 1;
    weekdays[score._date.getDay()].scores.push(score);
    hours[score._date.getHours()].count += 1;
    hours[score._date.getHours()].scores.push(score);
  }

  const monthCursor = new Date(today.getFullYear(), today.getMonth() - 11, 1);
  const monthly = Array.from({ length: 12 }, (_, index) => {
    const date = new Date(monthCursor.getFullYear(), monthCursor.getMonth() + index, 1);
    return {
      key: monthKey(date),
      label: new Intl.DateTimeFormat(undefined, { month: "short" }).format(date),
      longLabel: new Intl.DateTimeFormat(undefined, { month: "long", year: "numeric" }).format(date),
      date,
      count: 0,
      max: 0,
      average: 0,
      averagePp: 0,
      scores: [],
    };
  });
  const monthlyMap = new Map(monthly.map((item) => [item.key, item]));
  for (const score of dated) {
    const bucket = monthlyMap.get(monthKey(score._date));
    if (!bucket) continue;
    bucket.count += 1;
    bucket.max = Math.max(bucket.max, score._sr);
    bucket.scores.push(score);
  }
  for (const bucket of monthly) {
    if (!bucket.scores.length) continue;
    bucket.average = bucket.scores.reduce((sum, score) => sum + score._sr, 0) / bucket.scores.length;
    const ppScores = bucket.scores.filter((score) => Number.isFinite(score._pp));
    bucket.averagePp = ppScores.length
      ? ppScores.reduce((sum, score) => sum + score._pp, 0) / ppScores.length
      : 0;
  }

  const accuracyDefinitions = [
    { label: "99-100%", min: 99, max: 101 },
    { label: "97-99%", min: 97, max: 99 },
    { label: "95-97%", min: 95, max: 97 },
    { label: "90-95%", min: 90, max: 95 },
    { label: "Below 90%", min: -Infinity, max: 90 },
  ];
  const accuracyBands = accuracyDefinitions.map((band) => {
    const rows = normalized.filter((score) => score._accuracy != null && score._accuracy >= band.min && score._accuracy < band.max);
    return { ...band, ...withScores(band.label, rows) };
  });

  const ppScores = normalized.filter((score) => Number.isFinite(score._pp) && score._pp >= 0);
  const maxPp = Math.max(0, ...ppScores.map((score) => score._pp));
  const roughStep = Math.max(50, maxPp / 6);
  const ppStep = Math.max(50, Math.ceil(roughStep / 50) * 50);
  const ppBands = Array.from({ length: 6 }, (_, index) => {
    const min = index * ppStep;
    const max = index === 5 ? Infinity : min + ppStep;
    const rows = ppScores.filter((score) => score._pp >= min && score._pp < max);
    const label = max === Infinity ? `${Math.round(min)}+` : `${Math.round(min)}-${Math.round(max)}`;
    return { min, max, ...withScores(label, rows) };
  });

  const sample = (rows, limit = 1200) => {
    if (rows.length <= limit) return rows;
    const stepSize = Math.ceil(rows.length / limit);
    return rows.filter((_, index) => index % stepSize === 0).slice(0, limit);
  };

  const scatter = sample(normalized.filter((score) => score._accuracy != null)).map((score) => ({
    x: score._accuracy,
    y: score._sr,
    pp: score._pp || 0,
    label: `${score.artist} - ${score.title}`,
    score,
    scores: [score],
  }));

  const starPp = sample(ppScores).map((score) => ({
    x: score._sr,
    y: score._pp,
    accuracy: score._accuracy || 0,
    label: `${score.artist} - ${score.title}`,
    score,
    scores: [score],
  }));

  const topPp = [...ppScores]
    .sort((a, b) => b._pp - a._pp || b._sr - a._sr)
    .slice(0, 8)
    .map((score) => ({
      label: `${score.artist} - ${score.title}`,
      shortLabel: score.title,
      value: score._pp,
      count: score._pp,
      score,
      scores: [score],
    }));

  let streak = 0;
  const streakCursor = new Date(today);
  while (calendarCounts.has(dateKey(streakCursor))) {
    streak += 1;
    streakCursor.setDate(streakCursor.getDate() - 1);
  }

  return {
    distribution,
    records,
    mods,
    modes,
    ranks,
    artists,
    calendar,
    weekdays,
    hours,
    monthly,
    accuracyBands,
    ppBands,
    scatter,
    starPp,
    topPp,
    streak,
    recent: [...dated].reverse().slice(0, 12),
  };
}
