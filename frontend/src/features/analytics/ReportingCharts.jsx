import React from "react";

const number = new Intl.NumberFormat();
const metrics = [{ key: "meetings", name: "Meetings", color: "#f4f4f4" }, { key: "calls", name: "Calls", color: "#a5a5a5" }, { key: "visits", name: "Visits", color: "#717171" }];
const dateLabel = value => new Date(`${value.slice(0, 10)}T00:00:00Z`).toLocaleDateString(undefined, { day: "numeric", month: "short", timeZone: "UTC" });

function ChartHeader({ title, detail, id }) {
  return <header className="analytics-chart-heading"><div><h2 id={id}>{title}</h2><p>{detail}</p></div></header>;
}

export function InteractionActivity({ activity, granularity }) {
  const label = value => granularity === "monthly" ? new Date(`${value.slice(0,10)}T00:00:00Z`).toLocaleDateString(undefined, { month: "short", year: "numeric", timeZone: "UTC" }) : dateLabel(value);
  const max = Math.max(1, ...activity.flatMap(point => metrics.map(metric => point[metric.key])));
  const width = 670, height = 250, left = 42, right = 16, top = 20, bottom = 38;
  const x = i => activity.length <= 1 ? left + (width - left - right) / 2 : left + i / (activity.length - 1) * (width - left - right);
  const y = value => height - bottom - value / max * (height - top - bottom);
  const marks = activity.length ? [...new Set([0, Math.round((activity.length - 1) / 4), Math.round((activity.length - 1) / 2), Math.round(3 * (activity.length - 1) / 4), activity.length - 1])] : [];
  const ticks = [...new Set([0, Math.round(max / 3), Math.round(max * 2 / 3), max])];
  return <section className="analytics-card analytics-activity" aria-labelledby="activity-heading">
    <ChartHeader title="Interaction activity" detail={`${granularity === "monthly" ? "Monthly" : granularity === "weekly" ? "Weekly" : "Daily"} meetings, calls and visits in the selected period`} id="activity-heading" />
    <div className="analytics-legend">{metrics.map(metric => <span key={metric.key}><i style={{ background: metric.color }} />{metric.name}</span>)}</div>
    <div className="analytics-line-scroll"><svg className="analytics-line-chart" viewBox={`0 0 ${width} ${height}`} role="img" aria-label="Interaction activity line graph; detailed counts are available below">
      {ticks.map(tick => <g key={tick}><line x1={left} x2={width - right} y1={y(tick)} y2={y(tick)} stroke="#414141" strokeDasharray="4 4" /><text x={left - 8} y={y(tick) + 4} textAnchor="end">{tick}</text></g>)}
      {marks.map(i => <text key={i} x={x(i)} y={height - 12} textAnchor="middle">{label(activity[i].date)}</text>)}
      {metrics.map((metric, index) => <g key={metric.key}>
        <polyline points={activity.map((point, i) => `${x(i)},${y(point[metric.key])}`).join(" ")} stroke={metric.color} strokeWidth="2.5" strokeDasharray={index === 1 ? "6 4" : index === 2 ? "2 4" : undefined} fill="none" strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
        {activity.map((point, i) => <circle key={point.date} cx={x(i)} cy={y(point[metric.key])} r="2.6" fill={metric.color}><title>{label(point.date)} · {metric.name}: {point[metric.key]}</title></circle>)}
      </g>)}
    </svg></div>
    {activity.every(point => !point.meetings && !point.calls && !point.visits) && <p className="analytics-empty">No meetings, calls or visits in this period.</p>}
    <details className="analytics-data-details"><summary>View activity data</summary><div className="analytics-data-scroll"><table><thead><tr><th>Date</th>{metrics.map(metric => <th key={metric.key}>{metric.name}</th>)}</tr></thead><tbody>{activity.map(point => <tr key={point.date}><td>{label(point.date)}</td>{metrics.map(metric => <td key={metric.key}>{point[metric.key]}</td>)}</tr>)}</tbody></table></div></details>
  </section>;
}

export function FollowupStatusChart({ statuses }) {
  const entries = [["Pending", statuses.pending, "#bdbdbd"], ["In progress", statuses.in_progress, "#929292"], ["Overdue", statuses.overdue, "#535353"], ["Completed", statuses.completed, "#f1f1f1"], ["Cancelled", statuses.cancelled, "#757575"]];
  const total = entries.reduce((sum, entry) => sum + entry[1], 0);
  let offset = 0;
  const segments = entries.filter(entry => entry[1]).map(([, value, color]) => { const start = offset; offset += value / total * 100; return `${color} ${start}% ${offset}%`; });
  return <section className="analytics-card" aria-labelledby="followup-heading">
    <ChartHeader title="Follow-up status" detail="Current status of tasks due in the selected period" id="followup-heading" />
    <div className="analytics-sentiment-chart"><div className="analytics-donut" role="img" aria-label={`${total} tasks, ${entries.map(([label, value]) => `${label}: ${value}`).join(", ")}`} style={{ background: total ? `conic-gradient(${segments.join(",")})` : "#333333" }}><div><strong>{number.format(total)}</strong><span>Tasks due</span></div></div>
      <div className="analytics-sentiment-legend">{entries.map(([label, value, color]) => <div key={label}><i style={{ background: color }} /><span>{label}</span><strong>{number.format(value)}</strong><small>{total ? Math.round(value / total * 100) : 0}%</small></div>)}</div></div>
    {!total && <p className="analytics-empty">No follow-ups due during this period.</p>}
  </section>;
}

export function ComparisonChart({ comparison }) {
  const items = [...metrics, { key: "completed_followups", name: "Completed follow-ups" }];
  const maximum = Math.max(1, ...items.flatMap(item => [comparison.current[item.key], comparison.previous[item.key]]));
  return <section className="analytics-card" aria-labelledby="comparison-heading">
    <ChartHeader title="Performance comparison" detail={`Compared with ${dateLabel(comparison.previous_start)} – ${dateLabel(new Date(new Date(comparison.previous_end).getTime() - 1).toISOString())}`} id="comparison-heading" />
    <div className="analytics-legend"><span><i style={{background:"#ededed"}} />Selected period</span><span><i style={{background:"#777"}} />Previous period</span></div>
    <div className="analytics-comparison-list">{items.map(item => <div key={item.key}><strong>{item.name}</strong>{["current","previous"].map((period,index) => <div key={period} className="analytics-comparison-row"><div className="analytics-track" aria-hidden="true"><span style={{width:`${comparison[period][item.key]/maximum*100}%`,background:index ? "#777" : "#ededed"}} /></div><span aria-label={`${period} ${item.name}`}>{number.format(comparison[period][item.key])}</span></div>)}</div>)}</div>
  </section>;
}

export function CoverageChart({ assigned, contacted, percent }) {
  const remaining = Math.max(0, assigned - contacted);
  return <section className="analytics-card" aria-labelledby="coverage-heading">
    <ChartHeader title="HCP coverage" detail="Currently assigned doctors with a recorded interaction in the selected period" id="coverage-heading" />
    <div className="analytics-coverage-score"><strong>{percent == null ? "—" : `${percent}%`}</strong><span>{number.format(contacted)} of {number.format(assigned)} assigned HCPs</span></div>
    <div className="analytics-coverage-track" role="img" aria-label={`${contacted} contacted, ${remaining} remaining`}><span style={{width:`${percent || 0}%`}} /></div>
    <div className="analytics-coverage-details"><div><strong>{number.format(contacted)}</strong><span>Contacted</span></div><div><strong>{number.format(remaining)}</strong><span>Remaining</span></div></div>
    {!assigned && <p className="analytics-empty">No assigned doctors in this scope.</p>}
  </section>;
}

export function ComplianceChart({ compliance }) {
  const entries = [["Verified", compliance.verified, "#ededed"], ["Pending review", compliance.pending_review, "#9b9b9b"], ["Flagged", compliance.flagged, "#555555"]];
  const total = entries.reduce((sum, entry) => sum + entry[1], 0);
  return <section className="analytics-card" aria-labelledby="compliance-heading">
    <ChartHeader title="Compliance overview" detail="Current review status for interactions in the selected period" id="compliance-heading" />
    <div className="analytics-coverage-score"><strong>{number.format(total)}</strong><span>Interactions reviewed or awaiting review</span></div>
    <div className="analytics-compliance-track" role="img" aria-label={entries.map(([label,value])=>`${label}: ${value}`).join(", ")}>{entries.filter(entry=>entry[1]).map(([label,value,color])=><span key={label} style={{flex:value,background:color}} />)}</div>
    <div className="analytics-compliance-list">{entries.map(([label,value,color])=><div key={label}><span><i style={{background:color}} />{label}</span><strong>{number.format(value)}</strong></div>)}</div>
    {!total && <p className="analytics-empty">No interactions in this period.</p>}
  </section>;
}
