import React, { useEffect, useState } from "react";
import { api } from "../../app/api";

export const today = () => new Date().toISOString().slice(0, 10);
export const defaultFilters = () => ({ mode: "month", month: today().slice(0, 7), from_date: today().slice(0, 7) + "-01", to_date: today(), representative_id: "", product_id: "", interaction_type: "" });

function EntityFilter({ title, value, options, onChange, query, setQuery }) {
  return <div className="analytics-entity-filter">
    <label>Search {title.toLowerCase()}<input type="search" value={query} maxLength={title === "Representative" ? 100 : 150} placeholder="Name or ID" onChange={event => setQuery(event.target.value)} /></label>
    <label>{title}<select aria-label={title} value={value} onChange={event => onChange(event.target.value)}>
      <option value="">All</option>
      {value && !options.some(option => String(option.id) === value) && <option value={value}>Selected ID {value}</option>}
      {options.map(option => <option key={option.id} value={option.id}>{option.name} (ID {option.id})</option>)}
    </select></label>
  </div>;
}

export default function AnalyticsFilters({ role, onApply }) {
  const canRank = ["admin", "sales_manager"].includes(role);
  const [draft, setDraft] = useState(defaultFilters);
  const [repQuery, setRepQuery] = useState("");
  const [productQuery, setProductQuery] = useState("");
  const [options, setOptions] = useState({ representatives: [], products: [] });
  const [optionError, setOptionError] = useState("");
  const [error, setError] = useState("");
  const change = (key, value) => { setDraft(current => ({ ...current, [key]: value })); setError(""); };

  useEffect(() => {
    const controller = new AbortController();
    const timeout = setTimeout(() => {
      api(`analytics/options?${new URLSearchParams({ representative_query: repQuery, product_query: productQuery })}`, { signal: controller.signal })
        .then(result => { if (!controller.signal.aborted) { setOptions(result); setOptionError(""); } })
        .catch(err => { if (!controller.signal.aborted) setOptionError(err.message); });
    }, 250);
    return () => { clearTimeout(timeout); controller.abort(); };
  }, [repQuery, productQuery]);

  function submit(event) {
    event.preventDefault();
    if (draft.mode === "range") {
      const days = (Date.parse(draft.to_date) - Date.parse(draft.from_date)) / 86400000 + 1;
      if (!Number.isFinite(days) || days < 1 || days > 366 || draft.from_date < "2000-01-01" || draft.to_date > today()) {
        setError("Select a date range of up to 366 days, ending today or earlier.");
        return;
      }
    } else if (!/^\d{4}-(0[1-9]|1[0-2])$/.test(draft.month) || draft.month < "2000-01" || draft.month > today().slice(0, 7)) {
      setError("Select a valid reporting month.");
      return;
    }
    onApply(draft);
  }

  function reset() {
    const initial = defaultFilters();
    setDraft(initial); setRepQuery(""); setProductQuery(""); setError(""); onApply(initial);
  }

  return <form className="analytics-filter-panel" onSubmit={submit}>
    <div className="analytics-filter-grid">
      <label>Reporting period<select aria-label="Reporting period" value={draft.mode} onChange={event => change("mode", event.target.value)}><option value="month">Monthly</option><option value="range">Custom date range</option></select></label>
      {draft.mode === "month" ? <label>Reporting month<input type="month" value={draft.month} min="2000-01" max={today().slice(0, 7)} required onChange={event => change("month", event.target.value)} /></label> : <>
        <label>From date<input type="date" required min="2000-01-01" max={today()} value={draft.from_date} onChange={event => change("from_date", event.target.value)} /></label>
        <label>To date<input type="date" required min={draft.from_date || "2000-01-01"} max={today()} value={draft.to_date} onChange={event => change("to_date", event.target.value)} /></label>
      </>}
      <label>Interaction type<select aria-label="Interaction type" value={draft.interaction_type} onChange={event => change("interaction_type", event.target.value)}>
        <option value="">All types</option>{["meeting", "call", "visit", "email", "video_call", "other"].map(type => <option key={type} value={type}>{type.replace("_", " ")}</option>)}
      </select></label>
      {canRank && <EntityFilter title="Representative" value={draft.representative_id} options={options.representatives} onChange={value => change("representative_id", value)} query={repQuery} setQuery={setRepQuery} />}
      <EntityFilter title="Product" value={draft.product_id} options={options.products} onChange={value => change("product_id", value)} query={productQuery} setQuery={setProductQuery} />
    </div>
    <div className="analytics-filter-actions"><button className="analytics-primary" type="submit">Apply filters</button><button type="button" onClick={reset}>Reset filters</button>
      {(error || optionError) && <span role="alert">{error || optionError}</span>}</div>
  </form>;
}
