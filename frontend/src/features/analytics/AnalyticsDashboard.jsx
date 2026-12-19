import React, { useEffect, useState } from "react";
import { Activity, CalendarCheck, CalendarClock, ChartNoAxesCombined, Flag, RefreshCw, Target, UsersRound } from "lucide-react";
import { api } from "../../app/api";
import { ProductTrend, RepLeaderboard, SentimentChart } from "./AnalyticsCharts";
import AnalyticsFilters, { defaultFilters } from "./AnalyticsFilters";
import ReportExport from "../dataTransfer/ReportExport";
import { ComparisonChart, ComplianceChart, CoverageChart, FollowupStatusChart, InteractionActivity } from "./ReportingCharts";
import "./analytics.css";

const number = new Intl.NumberFormat();
const dateFormat = new Intl.DateTimeFormat(undefined, { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
const monthFormat = new Intl.DateTimeFormat(undefined, { month: "long", year: "numeric", timeZone: "UTC" });
const percentage = value => value == null ? "—" : `${value}%`;

function requestParams(filters) {
  const params = new URLSearchParams(filters.mode === "month" ? { month: filters.month } : { from_date: filters.from_date, to_date: filters.to_date });
  for (const key of ["representative_id", "product_id", "interaction_type"]) if (filters[key]) params.set(key, filters[key]);
  return params.toString();
}

function KPI({ icon: Icon, title, value, detail, live }) {
  return <article className="analytics-kpi">
    <div className="analytics-kpi-top"><span>{title}</span><Icon size={20} aria-hidden="true" /></div>
    <strong className="analytics-kpi-value">{typeof value === "number" ? number.format(value) : value}</strong>
    <div className="analytics-kpi-detail">{detail}{live && <span className="analytics-live">Current</span>}</div>
  </article>;
}

export default function AnalyticsDashboard({ role }) {
  const [filters, setFilters] = useState(defaultFilters);
  const [reload, setReload] = useState(0);
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const query = requestParams(filters);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true); setError("");
    api(`analytics/dashboard?${query}`, { signal: controller.signal })
      .then(result => { if (!controller.signal.aborted) setData({ query, report: result }); })
      .catch(err => { if (!controller.signal.aborted) setError(err.message); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [query, reload]);

  const report = data?.query === query ? data.report : null;
  const kpis = report?.kpis;
  const period = filters.mode === "month" ? monthFormat.format(new Date(`${filters.month}-01T00:00:00Z`)) : `${dateFormat.format(new Date(`${filters.from_date}T00:00:00Z`))} – ${dateFormat.format(new Date(`${filters.to_date}T00:00:00Z`))}`;
  return <div className="analytics-dashboard">
    <header className="analytics-header">
      <div><h1>Analytics Dashboard</h1><p>{role === "field_representative" ? "Your sales activity, assigned doctors and follow-ups" : role === "compliance_officer" ? "HCP activity and compliance oversight" : "Sales performance, follow-ups and compliance"}</p></div>
      <button type="button" onClick={() => setReload(value => value + 1)} disabled={loading} aria-label="Refresh analytics"><RefreshCw size={17} /> Refresh</button>
    </header>
    <AnalyticsFilters role={role} onApply={value => { setFilters(value); setReload(current => current + 1); }} />
    {["admin", "sales_manager", "field_representative"].includes(role) && <ReportExport filters={filters} personal={role === "field_representative"} />}
    <div className="analytics-period"><span>{period} · UTC{filters.representative_id ? ` · User ID ${filters.representative_id}` : ""}{filters.product_id ? ` · Product ID ${filters.product_id}` : ""}{filters.interaction_type ? ` · ${filters.interaction_type.replace("_", " ")}` : ""}</span>
      {report && <span>Updated {new Date(report.as_of).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit", timeZone: "UTC" })} UTC</span>}
    </div>
    {error && <p className="analytics-error" role="alert">{error} <button type="button" onClick={() => setReload(value => value + 1)}>Retry</button></p>}
    {loading && <p className="analytics-loading" role="status">Loading analytics…</p>}
    {report && <>
      <div className="analytics-kpis analytics-expanded-kpis">
        <KPI icon={UsersRound} title="Assigned doctors" value={kpis.assigned_hcps} detail="Assigned HCPs" live />
        <KPI icon={Activity} title="Visits & calls" value={kpis.visits + kpis.calls} detail={`${number.format(kpis.visits)} visits · ${number.format(kpis.calls)} calls`} />
        <KPI icon={Activity} title="Meetings" value={kpis.meetings} detail="Recorded in selected period" />
        <KPI icon={CalendarClock} title="Open follow-ups" value={kpis.open_followups} detail="Pending and in progress" live />
        <KPI icon={CalendarClock} title="Overdue follow-ups" value={kpis.overdue_followups} detail="Open tasks past deadline" live />
        <KPI icon={CalendarCheck} title="Completed follow-ups" value={kpis.completed_followups} detail="Recorded completions in period" />
        <KPI icon={Target} title="HCP coverage" value={percentage(kpis.coverage_percent)} detail={`${number.format(kpis.contacted_hcps)} assigned doctors contacted`} />
        <KPI icon={CalendarCheck} title="Follow-up completion rate" value={percentage(kpis.completion_rate)} detail="Completed / eligible tasks due in period" />
        {report.compliance && <KPI icon={Flag} title="Flagged reviews" value={kpis.flagged_reviews} detail="Current compliance flags" live />}
        {report.comparison && <KPI icon={ChartNoAxesCombined} title="Performance growth" value={kpis.growth_percent == null ? "—" : `${kpis.growth_percent > 0 ? "+" : ""}${kpis.growth_percent}%`} detail="Meetings, visits and calls vs previous period" />}
      </div>
      <div className="analytics-charts analytics-expanded-charts">
        <InteractionActivity activity={report.activity} granularity={report.activity_granularity} />
        <FollowupStatusChart statuses={report.followup_statuses} />
        {report.comparison && <ComparisonChart comparison={report.comparison} />}
        <CoverageChart assigned={kpis.assigned_hcps} contacted={kpis.contacted_hcps} percent={kpis.coverage_percent} />
        <ProductTrend products={report.products} weekLabels={report.week_labels} />
        <SentimentChart sentiment={report.sentiment} />
        {report.compliance && <ComplianceChart compliance={report.compliance} />}
        {report.representatives && <RepLeaderboard representatives={report.representatives} />}
      </div>
    </>}
  </div>;
}
