import React, { useEffect, useState } from "react";
import { Activity, CalendarClock, Flag, RefreshCw, UsersRound } from "lucide-react";
import { api } from "../../app/api";
import { ProductTrend, RepLeaderboard, SentimentChart } from "./AnalyticsCharts";
import "./analytics.css";

const number = new Intl.NumberFormat();
const monthFormat = new Intl.DateTimeFormat(undefined, { month: "long", year: "numeric", timeZone: "UTC" });
const currentMonth = () => new Date().toISOString().slice(0, 7);

function KPI({ icon: Icon, title, value, detail, live }) {
  return <article className="analytics-kpi">
    <div className="analytics-kpi-top"><span>{title}</span><Icon size={20} aria-hidden="true" /></div>
    <strong className="analytics-kpi-value">{number.format(value)}</strong>
    <div className="analytics-kpi-detail">{detail}{live && <span className="analytics-live">Current</span>}</div>
  </article>;
}

export default function AnalyticsDashboard() {
  const [month, setMonth] = useState(currentMonth);
  const [reload, setReload] = useState(0);
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError("");
    api(`analytics/dashboard?month=${encodeURIComponent(month)}`, { signal: controller.signal })
      .then(result => { if (!controller.signal.aborted) setData(result); })
      .catch(err => { if (!controller.signal.aborted) setError(err.message); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [month, reload]);

  const report = data?.month === month ? data : null;
  const kpis = report?.kpis;
  return <div className="analytics-dashboard">
    <header className="analytics-header">
      <div><h1>Analytics Dashboard</h1><p>Sales activity, follow-ups and HCP feedback</p></div>
      <div className="analytics-controls">
        <label>Reporting month<input type="month" value={month} min="2000-01" max={currentMonth()}
          onChange={event => {
            const value = event.target.value;
            if (/^\d{4}-(0[1-9]|1[0-2])$/.test(value) && value >= "2000-01" && value <= currentMonth()) setMonth(value);
          }} /></label>
        <button type="button" onClick={() => setReload(value => value + 1)} disabled={loading} aria-label="Refresh analytics"><RefreshCw size={17} /> Refresh</button>
      </div>
    </header>
    <div className="analytics-period"><span>{monthFormat.format(new Date(`${month}-01T00:00:00Z`))} · UTC</span>
      {report && <span>Updated {new Date(report.as_of).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit", timeZone: "UTC" })} UTC</span>}
    </div>
    {error && <p className="analytics-error" role="alert">{error} <button type="button" onClick={() => setReload(value => value + 1)}>Retry</button></p>}
    {loading && <p className="analytics-loading" role="status">Loading analytics…</p>}
    {report && <>
      <div className="analytics-kpis">
        <KPI icon={UsersRound} title="Assigned doctors" value={kpis.assigned_hcps} detail="Currently assigned HCPs" live />
        <KPI icon={Activity} title="Visits & calls" value={kpis.visits + kpis.calls} detail={`${number.format(kpis.visits)} visits · ${number.format(kpis.calls)} calls`} />
        <KPI icon={CalendarClock} title="Open follow-ups" value={kpis.open_followups} detail={`${number.format(kpis.overdue_followups)} overdue · pending/in progress`} live />
        <KPI icon={Flag} title="Flagged reviews" value={kpis.flagged_reviews} detail="Current compliance flags" live />
      </div>
      <div className="analytics-charts">
        <ProductTrend products={report.products} weekLabels={report.week_labels} />
        <SentimentChart sentiment={report.sentiment} />
        <RepLeaderboard representatives={report.representatives} />
      </div>
    </>}
  </div>;
}
