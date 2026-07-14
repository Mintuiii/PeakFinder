import { useId } from "react";
import { fallbackImage, formatDate, formatStar, modLabel } from "./analytics";
import Icon from "./Icons";

function activateWithKeyboard(event, action) {
  if (event.key === "Enter" || event.key === " ") {
    event.preventDefault();
    action();
  }
}

function finiteValues(values) {
  return values.map(Number).filter(Number.isFinite);
}

function median(values) {
  const rows = finiteValues(values).sort((a, b) => a - b);
  if (!rows.length) return 0;
  const middle = Math.floor(rows.length / 2);
  return rows.length % 2 ? rows[middle] : (rows[middle - 1] + rows[middle]) / 2;
}

function paddedDomain(values, { minimum = -Infinity, maximum = Infinity, step = 1, minSpan = step * 2 } = {}) {
  const rows = finiteValues(values);
  if (!rows.length) return [0, 1];
  let low = Math.min(...rows);
  let high = Math.max(...rows);
  const padding = Math.max(step, (high - low) * 0.08);
  low = Math.floor((low - padding) / step) * step;
  high = Math.ceil((high + padding) / step) * step;
  low = Math.max(minimum, low);
  high = Math.min(maximum, high);
  if (high - low < minSpan) {
    const midpoint = (high + low) / 2;
    low = Math.max(minimum, midpoint - minSpan / 2);
    high = Math.min(maximum, midpoint + minSpan / 2);
  }
  if (high <= low) high = low + step;
  return [low, high];
}

function ticksBetween(low, high, count = 5) {
  if (count <= 1 || high <= low) return [low];
  return Array.from({ length: count }, (_, index) => low + ((high - low) * index) / (count - 1));
}

function regression(points) {
  const rows = points.filter((point) => Number.isFinite(point.x) && Number.isFinite(point.y));
  if (rows.length < 2) return null;
  const meanX = rows.reduce((sum, point) => sum + point.x, 0) / rows.length;
  const meanY = rows.reduce((sum, point) => sum + point.y, 0) / rows.length;
  let numerator = 0;
  let denominatorX = 0;
  let denominatorY = 0;
  for (const point of rows) {
    const dx = point.x - meanX;
    const dy = point.y - meanY;
    numerator += dx * dy;
    denominatorX += dx * dx;
    denominatorY += dy * dy;
  }
  if (!denominatorX) return null;
  const slope = numerator / denominatorX;
  const intercept = meanY - slope * meanX;
  const correlation = denominatorY ? numerator / Math.sqrt(denominatorX * denominatorY) : 0;
  return { slope, intercept, correlation };
}

function ChartStats({ items }) {
  return (
    <div className="chart-summary-strip">
      {items.map((item) => (
        <div key={item.label}><span>{item.label}</span><strong>{item.value}</strong></div>
      ))}
    </div>
  );
}

function ChartHighlights({ items, onSelect }) {
  return (
    <div className="chart-highlight-row">
      {items.filter((item) => item?.point).map((item) => (
        <button type="button" key={item.label} onClick={() => onSelect?.(item.point)} disabled={!onSelect}>
          <span>{item.label}</span>
          <strong>{item.point.score?.title || item.point.label}</strong>
          <small>{item.value}</small>
          <Icon name="arrow" size={14} />
        </button>
      ))}
    </div>
  );
}

export function EmptyChart({ message = "Run your first import to see this view." }) {
  return (
    <div className="chart-empty">
      <div className="chart-empty-orb"><Icon name="chart" size={22} /></div>
      <p>{message}</p>
    </div>
  );
}

export function DistributionChart({ bins, activeRange, onSelect }) {
  if (!bins?.some((bin) => bin.count)) return <EmptyChart />;
  const max = Math.max(1, ...bins.map((bin) => bin.count));
  return (
    <div className="distribution-chart" aria-label="Star rating distribution">
      {bins.map((bin, index) => {
        const active = activeRange === index;
        const height = Math.max(5, (bin.count / max) * 100);
        return (
          <button
            type="button"
            className={`distribution-column ${active ? "is-active" : ""}`}
            key={bin.label}
            onClick={() => onSelect?.(active ? null : index, bin)}
            title={`${bin.count} scores from ${bin.label} stars. Click to see maps.`}
          >
            <span className="distribution-count">{bin.count}</span>
            <span className="distribution-track">
              <span className="distribution-fill" style={{ height: `${height}%` }} />
            </span>
            <span className="distribution-label">{bin.label}</span>
          </button>
        );
      })}
    </div>
  );
}

export function ProgressionChart({ records, onSelect }) {
  if (!records?.length) return <EmptyChart message="Your record progression will appear after scores are imported." />;

  const width = 760;
  const height = 250;
  const pad = { left: 46, right: 24, top: 20, bottom: 38 };
  const minTime = records[0].date.getTime();
  const maxTime = records.at(-1).date.getTime();
  const minValue = Math.floor(Math.min(...records.map((item) => item.value)) * 2) / 2 - 0.25;
  const maxValue = Math.ceil(Math.max(...records.map((item) => item.value)) * 2) / 2 + 0.25;
  const x = (date) => {
    if (maxTime === minTime) return width / 2;
    return pad.left + ((date.getTime() - minTime) / (maxTime - minTime)) * (width - pad.left - pad.right);
  };
  const y = (value) => pad.top + ((maxValue - value) / Math.max(0.01, maxValue - minValue)) * (height - pad.top - pad.bottom);
  const line = records.map((item) => `${x(item.date)},${y(item.value)}`).join(" ");
  const area = `${pad.left},${height - pad.bottom} ${line} ${x(records.at(-1).date)},${height - pad.bottom}`;
  const ticks = Array.from({ length: 4 }, (_, index) => minValue + ((maxValue - minValue) * index) / 3);

  return (
    <div className="svg-chart-wrap">
      <svg viewBox={`0 0 ${width} ${height}`} className="svg-chart" role="img" aria-label="Personal star rating record over time">
        <defs>
          <linearGradient id="recordArea" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="var(--pink)" stopOpacity="0.38" />
            <stop offset="100%" stopColor="var(--pink)" stopOpacity="0" />
          </linearGradient>
          <linearGradient id="recordLine" x1="0" y1="0" x2="1" y2="0">
            <stop offset="0%" stopColor="var(--violet)" />
            <stop offset="100%" stopColor="var(--pink)" />
          </linearGradient>
        </defs>
        {ticks.map((tick) => (
          <g key={tick}>
            <line x1={pad.left} x2={width - pad.right} y1={y(tick)} y2={y(tick)} className="chart-grid-line" />
            <text x={pad.left - 10} y={y(tick) + 4} textAnchor="end" className="chart-axis-label">
              {formatStar(tick)}
            </text>
          </g>
        ))}
        <polygon points={area} fill="url(#recordArea)" />
        <polyline points={line} fill="none" stroke="url(#recordLine)" strokeWidth="4" strokeLinejoin="round" strokeLinecap="round" />
        {records.map((item, index) => {
          const action = () => onSelect?.(item);
          return (
            <g
              key={`${item.date}-${item.value}`}
              className={onSelect ? "chart-hit-target" : ""}
              role={onSelect ? "button" : undefined}
              tabIndex={onSelect ? 0 : undefined}
              aria-label={onSelect ? `See the map that set the ${formatStar(item.value)} star record` : undefined}
              onClick={action}
              onKeyDown={(event) => onSelect && activateWithKeyboard(event, action)}
            >
              <circle cx={x(item.date)} cy={y(item.value)} r="11" fill="transparent" />
              <circle cx={x(item.date)} cy={y(item.value)} r={index === records.length - 1 ? 5 : 3} className="record-point">
                <title>{`${formatStar(item.value)} stars - ${item.title} - ${formatDate(item.date)}. Click to see map.`}</title>
              </circle>
            </g>
          );
        })}
        <text x={pad.left} y={height - 10} className="chart-axis-label">{formatDate(records[0].date)}</text>
        <text x={width - pad.right} y={height - 10} textAnchor="end" className="chart-axis-label">{formatDate(records.at(-1).date)}</text>
      </svg>
    </div>
  );
}

export function ActivityHeatmap({ days, onSelect }) {
  if (!days?.length) return <EmptyChart />;
  const max = Math.max(1, ...days.map((day) => day.count));
  return (
    <div className="heatmap-wrap">
      <div className="heatmap-weekdays" aria-hidden="true">
        <span>Sun</span><span>Tue</span><span>Thu</span><span>Sat</span>
      </div>
      <div className="heatmap-grid" aria-label="Score activity over the last sixteen weeks">
        {days.map((day) => {
          const level = day.count === 0 ? 0 : Math.max(1, Math.ceil((day.count / max) * 4));
          return (
            <button
              type="button"
              key={day.key}
              className={`heat-cell level-${level} ${day.future ? "is-future" : ""}`}
              title={`${formatDate(day.date)}: ${day.count} score${day.count === 1 ? "" : "s"}${day.max ? `, max ${formatStar(day.max)} stars` : ""}${day.count ? ". Click to see maps." : ""}`}
              disabled={day.future || !day.count || !onSelect}
              onClick={() => onSelect?.(day)}
              aria-label={`${formatDate(day.date)}, ${day.count} scores`}
            />
          );
        })}
      </div>
      <div className="heatmap-legend">
        <span>Less</span>
        {[0, 1, 2, 3, 4].map((level) => <i key={level} className={`heat-cell level-${level}`} />)}
        <span>More</span>
      </div>
    </div>
  );
}

export function BreakdownBars({ items, emptyMessage, valueFormatter, onSelect, limit }) {
  const visible = limit ? items?.slice(0, limit) : items;
  if (!visible?.length || !visible.some((item) => item.count)) return <EmptyChart message={emptyMessage} />;
  const max = Math.max(1, ...visible.map((item) => item.count));
  return (
    <div className="breakdown-list">
      {visible.map((item, index) => (
        <button
          type="button"
          className="breakdown-row"
          key={item.label}
          disabled={!onSelect || !item.count}
          onClick={() => onSelect?.(item)}
          title={onSelect && item.count ? `See ${item.count} matching map${item.count === 1 ? "" : "s"}` : undefined}
        >
          <div className="breakdown-meta">
            <span><i className={`series-dot series-${index % 8}`} />{item.label}</span>
            <strong>{valueFormatter ? valueFormatter(item.count) : item.count}</strong>
          </div>
          <div className="breakdown-track">
            <span className={`series-fill series-${index % 8}`} style={{ width: `${Math.max(3, (item.count / max) * 100)}%` }} />
          </div>
        </button>
      ))}
    </div>
  );
}

export function ScatterChart({ points, threshold, onSelect }) {
  const clipId = useId().replaceAll(":", "");
  if (!points?.length) return <EmptyChart message="Accuracy data will appear here when available." />;
  const width = 1000;
  const height = 420;
  const pad = { left: 76, right: 42, top: 34, bottom: 66 };
  const accuracyValues = finiteValues(points.map((point) => point.x));
  const starValues = finiteValues(points.map((point) => point.y));
  const [minX, maxX] = paddedDomain(accuracyValues, { minimum: 0, maximum: 100, step: 0.5, minSpan: 2 });
  const thresholdValue = Number(threshold);
  const yDomainValues = Number.isFinite(thresholdValue) && thresholdValue >= Math.min(...starValues) - 1
    ? [...starValues, thresholdValue]
    : starValues;
  const [minY, maxY] = paddedDomain(yDomainValues, { minimum: 0, step: 0.1, minSpan: 0.6 });
  const plotWidth = width - pad.left - pad.right;
  const plotHeight = height - pad.top - pad.bottom;
  const x = (value) => pad.left + ((value - minX) / Math.max(0.001, maxX - minX)) * plotWidth;
  const y = (value) => pad.top + ((maxY - value) / Math.max(0.001, maxY - minY)) * plotHeight;
  const xTicks = ticksBetween(minX, maxX, 6);
  const yTicks = ticksBetween(minY, maxY, 5);
  const trend = regression(points);
  const trendStart = trend ? { x: minX, y: trend.intercept + trend.slope * minX } : null;
  const trendEnd = trend ? { x: maxX, y: trend.intercept + trend.slope * maxX } : null;
  const correlationLabel = !trend
    ? "Not enough data"
    : Math.abs(trend.correlation) < 0.15
      ? "Mostly flat"
      : `${trend.correlation > 0 ? "Positive" : "Negative"} trend`;
  const highest = Math.max(...starValues);
  const hardestPoint = [...points].sort((a, b) => b.y - a.y || b.x - a.x)[0];
  const mostAccuratePoint = [...points].sort((a, b) => b.x - a.x || b.y - a.y)[0];
  const highestPpPoint = [...points].filter((point) => Number(point.pp) > 0).sort((a, b) => b.pp - a.pp)[0];

  return (
    <div className="scatter-composite">
      <div className="svg-chart-wrap scatter-chart-wrap">
        <svg viewBox={`0 0 ${width} ${height}`} preserveAspectRatio="xMidYMid meet" className="svg-chart responsive-scatter" role="img" aria-label="Star rating compared with accuracy">
          <defs><clipPath id={clipId}><rect x={pad.left} y={pad.top} width={plotWidth} height={plotHeight} rx="8" /></clipPath></defs>
          {xTicks.map((tick) => (
            <g key={`x-${tick}`}>
              <line x1={x(tick)} x2={x(tick)} y1={pad.top} y2={height - pad.bottom} className="chart-grid-line" />
              <text x={x(tick)} y={height - 30} textAnchor="middle" className="chart-axis-label">{tick.toFixed(tick % 1 ? 1 : 0)}%</text>
            </g>
          ))}
          {yTicks.map((tick) => (
            <g key={`y-${tick}`}>
              <line x1={pad.left} x2={width - pad.right} y1={y(tick)} y2={y(tick)} className="chart-grid-line" />
              <text x={pad.left - 12} y={y(tick) + 4} textAnchor="end" className="chart-axis-label">{formatStar(tick)}</text>
            </g>
          ))}
          <text x={pad.left + plotWidth / 2} y={height - 7} textAnchor="middle" className="chart-axis-title">Accuracy</text>
          <text transform={`translate(18 ${pad.top + plotHeight / 2}) rotate(-90)`} textAnchor="middle" className="chart-axis-title">Star rating</text>
          <g clipPath={`url(#${clipId})`}>
            {Number.isFinite(thresholdValue) && thresholdValue >= minY && thresholdValue <= maxY && (
              <>
                <line x1={pad.left} x2={width - pad.right} y1={y(thresholdValue)} y2={y(thresholdValue)} className="chart-threshold-line" />
                <text x={width - pad.right - 6} y={y(thresholdValue) - 7} textAnchor="end" className="chart-threshold-label">library threshold · {formatStar(thresholdValue)}★</text>
              </>
            )}
            {trendStart && trendEnd && (
              <line x1={x(trendStart.x)} y1={y(trendStart.y)} x2={x(trendEnd.x)} y2={y(trendEnd.y)} className="chart-trend-line" />
            )}
            {points.map((point, index) => {
              const action = () => onSelect?.(point);
              return (
                <circle
                  key={`${point.label}-${index}`}
                  cx={x(point.x)}
                  cy={y(point.y)}
                  r={Math.min(8.5, Math.max(3.3, 3.3 + Number(point.pp || 0) / 360))}
                  className={`scatter-point ${onSelect ? "is-clickable" : ""}`}
                  role={onSelect ? "button" : undefined}
                  tabIndex={onSelect ? 0 : undefined}
                  onClick={action}
                  onKeyDown={(event) => onSelect && activateWithKeyboard(event, action)}
                >
                  <title>{`${point.label}: ${formatStar(point.y, " stars")}, ${point.x.toFixed(2)}%, ${point.pp ? Math.round(point.pp) + "pp" : "no pp"}. Click to see map.`}</title>
                </circle>
              );
            })}
          </g>
        </svg>
      </div>
      <ChartStats items={[
        { label: "Shown", value: points.length.toLocaleString() },
        { label: "Accuracy range", value: `${Math.min(...accuracyValues).toFixed(2)}–${Math.max(...accuracyValues).toFixed(2)}%` },
        { label: "Median acc", value: `${median(accuracyValues).toFixed(2)}%` },
        { label: "SR range", value: `${formatStar(Math.min(...starValues))}–${formatStar(highest)}` },
        { label: "Relationship", value: correlationLabel },
      ]} />
      <ChartHighlights onSelect={onSelect} items={[
        { label: "Hardest shown", point: hardestPoint, value: `${formatStar(hardestPoint?.y)}★ · ${hardestPoint?.x.toFixed(2)}%` },
        { label: "Most accurate", point: mostAccuratePoint, value: `${mostAccuratePoint?.x.toFixed(2)}% · ${formatStar(mostAccuratePoint?.y)}★` },
        { label: "Highest PP", point: highestPpPoint, value: highestPpPoint ? `${Math.round(highestPpPoint.pp)}pp · ${formatStar(highestPpPoint.y)}★` : "No PP" },
      ]} />
    </div>
  );
}

export function StarPpScatter({ points, onSelect }) {
  const clipId = useId().replaceAll(":", "");
  if (!points?.length) return <EmptyChart message="PP data will appear here when available." />;
  const width = 1000;
  const height = 420;
  const pad = { left: 80, right: 42, top: 34, bottom: 66 };
  const starValues = finiteValues(points.map((point) => point.x));
  const ppValues = finiteValues(points.map((point) => point.y));
  const [minX, maxX] = paddedDomain(starValues, { minimum: 0, step: 0.1, minSpan: 0.6 });
  const [minY, maxY] = paddedDomain(ppValues, { minimum: 0, step: 25, minSpan: 100 });
  const plotWidth = width - pad.left - pad.right;
  const plotHeight = height - pad.top - pad.bottom;
  const x = (value) => pad.left + ((value - minX) / Math.max(0.001, maxX - minX)) * plotWidth;
  const y = (value) => pad.top + ((maxY - value) / Math.max(1, maxY - minY)) * plotHeight;
  const xTicks = ticksBetween(minX, maxX, 6);
  const yTicks = ticksBetween(minY, maxY, 5);
  const trend = regression(points);
  const highestPpPoint = [...points].sort((a, b) => b.y - a.y || b.x - a.x)[0];
  const hardestPoint = [...points].sort((a, b) => b.x - a.x || b.y - a.y)[0];
  const bestAccuracyPoint = [...points].sort((a, b) => b.accuracy - a.accuracy || b.y - a.y)[0];
  return (
    <div className="scatter-composite">
      <div className="svg-chart-wrap scatter-chart-wrap">
        <svg viewBox={`0 0 ${width} ${height}`} preserveAspectRatio="xMidYMid meet" className="svg-chart responsive-scatter" role="img" aria-label="PP compared with star rating">
          <defs><clipPath id={clipId}><rect x={pad.left} y={pad.top} width={plotWidth} height={plotHeight} rx="8" /></clipPath></defs>
          {xTicks.map((tick) => (
            <g key={`sx-${tick}`}>
              <line x1={x(tick)} x2={x(tick)} y1={pad.top} y2={height - pad.bottom} className="chart-grid-line" />
              <text x={x(tick)} y={height - 30} textAnchor="middle" className="chart-axis-label">{formatStar(tick, "★")}</text>
            </g>
          ))}
          {yTicks.map((tick) => (
            <g key={`py-${tick}`}>
              <line x1={pad.left} x2={width - pad.right} y1={y(tick)} y2={y(tick)} className="chart-grid-line" />
              <text x={pad.left - 12} y={y(tick) + 4} textAnchor="end" className="chart-axis-label">{Math.round(tick)}pp</text>
            </g>
          ))}
          <text x={pad.left + plotWidth / 2} y={height - 7} textAnchor="middle" className="chart-axis-title">Star rating</text>
          <text transform={`translate(18 ${pad.top + plotHeight / 2}) rotate(-90)`} textAnchor="middle" className="chart-axis-title">Performance points</text>
          <g clipPath={`url(#${clipId})`}>
            {trend && <line x1={x(minX)} y1={y(trend.intercept + trend.slope * minX)} x2={x(maxX)} y2={y(trend.intercept + trend.slope * maxX)} className="chart-trend-line secondary" />}
            {points.map((point, index) => {
              const action = () => onSelect?.(point);
              return (
                <circle
                  key={`${point.label}-pp-${index}`}
                  cx={x(point.x)}
                  cy={y(point.y)}
                  r={Math.min(8.5, Math.max(3.4, 3.4 + Number(point.accuracy || 0) / 34))}
                  className={`scatter-point secondary ${onSelect ? "is-clickable" : ""}`}
                  role={onSelect ? "button" : undefined}
                  tabIndex={onSelect ? 0 : undefined}
                  onClick={action}
                  onKeyDown={(event) => onSelect && activateWithKeyboard(event, action)}
                >
                  <title>{`${point.label}: ${formatStar(point.x, " stars")}, ${Math.round(point.y)}pp, ${point.accuracy.toFixed(2)}%. Click to see map.`}</title>
                </circle>
              );
            })}
          </g>
        </svg>
      </div>
      <ChartStats items={[
        { label: "Shown", value: points.length.toLocaleString() },
        { label: "SR range", value: `${formatStar(Math.min(...starValues))}–${formatStar(Math.max(...starValues))}` },
        { label: "Median SR", value: formatStar(median(starValues)) },
        { label: "Median PP", value: `${Math.round(median(ppValues))}pp` },
        { label: "PP range", value: `${Math.round(Math.min(...ppValues))}–${Math.round(Math.max(...ppValues))}pp` },
      ]} />
      <ChartHighlights onSelect={onSelect} items={[
        { label: "Highest PP", point: highestPpPoint, value: `${Math.round(highestPpPoint?.y || 0)}pp · ${formatStar(highestPpPoint?.x)}★` },
        { label: "Hardest shown", point: hardestPoint, value: `${formatStar(hardestPoint?.x)}★ · ${Math.round(hardestPoint?.y || 0)}pp` },
        { label: "Best accuracy", point: bestAccuracyPoint, value: `${bestAccuracyPoint?.accuracy.toFixed(2)}% · ${Math.round(bestAccuracyPoint?.y || 0)}pp` },
      ]} />
    </div>
  );
}

export function CompactBars({ items, formatter = (value) => value, onSelect }) {
  const max = Math.max(1, ...items.map((item) => item.count));
  return (
    <div className="compact-bars">
      {items.map((item, index) => (
        <button
          type="button"
          className="compact-bar"
          key={item.label}
          title={`${item.label}: ${item.count}${onSelect && item.count ? ". Click to see maps." : ""}`}
          disabled={!onSelect || !item.count}
          onClick={() => onSelect?.(item)}
        >
          <span className={`compact-bar-fill series-${index % 8}`} style={{ height: `${Math.max(4, (item.count / max) * 100)}%` }} />
          <span className="compact-bar-label">{formatter(item.label)}</span>
        </button>
      ))}
    </div>
  );
}

export function DonutChart({ items, onSelect, centerLabel = "scores", centerValue }) {
  const visible = (items || []).filter((item) => item.count > 0);
  if (!visible.length) return <EmptyChart />;
  const total = visible.reduce((sum, item) => sum + item.count, 0);
  let offset = 0;
  const segments = visible.map((item, index) => {
    const percent = (item.count / total) * 100;
    const segment = { ...item, percent, offset, index };
    offset += percent;
    return segment;
  });
  return (
    <div className="donut-layout">
      <div className="donut-wrap">
        <svg viewBox="0 0 120 120" className="donut-chart" role="img" aria-label={`${centerLabel} breakdown`}>
          <circle className="donut-base" cx="60" cy="60" r="44" pathLength="100" />
          {segments.map((segment) => (
            <circle
              key={segment.label}
              className={`donut-segment series-${segment.index % 8} ${onSelect ? "is-clickable" : ""}`}
              cx="60"
              cy="60"
              r="44"
              pathLength="100"
              strokeDasharray={`${Math.max(0.75, segment.percent - 0.9)} ${100 - Math.max(0.75, segment.percent - 0.9)}`}
              strokeDashoffset={-segment.offset}
              role={onSelect ? "button" : undefined}
              tabIndex={onSelect ? 0 : undefined}
              onClick={() => onSelect?.(segment)}
              onKeyDown={(event) => onSelect && activateWithKeyboard(event, () => onSelect(segment))}
            >
              <title>{`${segment.label}: ${segment.count} (${segment.percent.toFixed(1)}%). Click to see maps.`}</title>
            </circle>
          ))}
        </svg>
        <div className="donut-center"><strong>{centerValue ?? total.toLocaleString()}</strong><span>{centerLabel}</span></div>
      </div>
      <div className="donut-legend">
        {segments.map((segment) => (
          <button type="button" key={segment.label} onClick={() => onSelect?.(segment)} disabled={!onSelect}>
            <i className={`series-dot series-${segment.index % 8}`} />
            <span>{segment.label}</span>
            <strong>{segment.count}</strong>
          </button>
        ))}
      </div>
    </div>
  );
}

export function MonthlyChart({ items, onSelect }) {
  if (!items?.some((item) => item.count)) return <EmptyChart message="Monthly activity will appear after scores are imported." />;
  const width = 820;
  const height = 280;
  const pad = { left: 44, right: 24, top: 26, bottom: 40 };
  const chartWidth = width - pad.left - pad.right;
  const chartHeight = height - pad.top - pad.bottom;
  const slot = chartWidth / items.length;
  const barWidth = Math.max(12, slot * 0.58);
  const maxCount = Math.max(1, ...items.map((item) => item.count));
  const maxSr = Math.max(1, ...items.map((item) => item.max));
  const minNonZeroSr = Math.min(...items.filter((item) => item.max > 0).map((item) => item.max));
  const minSr = Number.isFinite(minNonZeroSr) ? Math.floor(minNonZeroSr * 2) / 2 - 0.25 : 0;
  const x = (index) => pad.left + slot * index + slot / 2;
  const barY = (count) => pad.top + chartHeight - (count / maxCount) * chartHeight;
  const srY = (value) => pad.top + ((maxSr - value) / Math.max(0.1, maxSr - minSr)) * chartHeight;
  const linePoints = items.filter((item) => item.max > 0).map((item) => {
    const actualIndex = items.indexOf(item);
    return `${x(actualIndex)},${srY(item.max)}`;
  }).join(" ");
  return (
    <div className="svg-chart-wrap monthly-chart-wrap">
      <svg viewBox={`0 0 ${width} ${height}`} className="svg-chart monthly-chart" role="img" aria-label="Monthly score activity and peak star rating">
        {[0, 0.5, 1].map((ratio) => {
          const value = Math.round(maxCount * ratio);
          const y = pad.top + chartHeight - ratio * chartHeight;
          return (
            <g key={ratio}>
              <line x1={pad.left} x2={width - pad.right} y1={y} y2={y} className="chart-grid-line" />
              <text x={pad.left - 8} y={y + 4} textAnchor="end" className="chart-axis-label">{value}</text>
            </g>
          );
        })}
        {items.map((item, index) => (
          <g
            key={item.key}
            className={item.count && onSelect ? "chart-hit-target" : ""}
            role={item.count && onSelect ? "button" : undefined}
            tabIndex={item.count && onSelect ? 0 : undefined}
            onClick={() => item.count && onSelect?.(item)}
            onKeyDown={(event) => item.count && onSelect && activateWithKeyboard(event, () => onSelect(item))}
          >
            <rect x={x(index) - slot / 2 + 2} y={pad.top} width={slot - 4} height={chartHeight} fill="transparent" />
            <rect
              className={`monthly-bar series-${index % 8}`}
              x={x(index) - barWidth / 2}
              y={barY(item.count)}
              width={barWidth}
              height={Math.max(item.count ? 4 : 1, pad.top + chartHeight - barY(item.count))}
              rx="6"
            >
              <title>{`${item.longLabel}: ${item.count} scores${item.max ? `, max ${formatStar(item.max)} stars` : ""}. Click to see maps.`}</title>
            </rect>
            <text x={x(index)} y={height - 14} textAnchor="middle" className="chart-axis-label">{item.label}</text>
          </g>
        ))}
        {linePoints && <polyline points={linePoints} fill="none" className="monthly-peak-line" strokeWidth="3.5" strokeLinejoin="round" strokeLinecap="round" />}
        {items.map((item, index) => item.max > 0 && (
          <circle key={`${item.key}-peak`} cx={x(index)} cy={srY(item.max)} r="4" className="monthly-peak-point">
            <title>{`${item.longLabel} peak: ${formatStar(item.max)} stars`}</title>
          </circle>
        ))}
      </svg>
      <div className="chart-key"><span><i className="key-bar" />Score count</span><span><i className="key-line" />Monthly peak SR</span></div>
    </div>
  );
}

export function TopScoreChart({ items, onSelect }) {
  if (!items?.length) return <EmptyChart message="PP data will appear here when available." />;
  const max = Math.max(1, ...items.map((item) => item.value));
  return (
    <div className="top-score-chart">
      {items.map((item, index) => (
        <button type="button" key={`${item.label}-${index}`} onClick={() => onSelect?.(item)} disabled={!onSelect}>
          <span className="top-score-rank">{String(index + 1).padStart(2, "0")}</span>
          <span className="top-score-copy"><strong>{item.shortLabel || item.label}</strong><small>{item.score?.artist || ""}</small></span>
          <span className="top-score-track"><i className={`series-fill series-${index % 8}`} style={{ width: `${Math.max(8, (item.value / max) * 100)}%` }} /></span>
          <b>{Math.round(item.value)}pp</b>
        </button>
      ))}
    </div>
  );
}

export function ScoreMini({ score, onClick }) {
  const content = (
    <>
      {score.cover_url ? <img src={score.cover_url} alt="" loading="lazy" onError={fallbackImage} /> : <span className="score-mini-placeholder" />}
      <div className="score-mini-copy">
        <strong>{score.title}</strong>
        <span>{score.artist} / {score.difficulty_name}</span>
        <small>{formatDate(score.ended_at)} / {modLabel(score.mods)}</small>
      </div>
      <b>{formatStar(score.star_rating)}<span> stars</span></b>
    </>
  );
  if (onClick) return <button type="button" className="score-mini" onClick={() => onClick(score)}>{content}</button>;
  return <div className="score-mini">{content}</div>;
}
