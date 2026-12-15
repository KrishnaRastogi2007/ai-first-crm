import React, { useEffect, useState } from "react";
import { ChevronDown, RefreshCw } from "lucide-react";
import { api } from "../../app/api";
import "./MailDelivery.css";

const types = { reset: "Password reset", reminder: "Follow-up reminder" };
const statuses = {
  accepted: "Accepted", delivered: "Delivered", deferred: "Deferred",
  soft_bounce: "Soft bounce", hard_bounce: "Hard bounce",
  blocked: "Blocked", invalid: "Invalid email",
};
const clock = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "medium" });

function timestamp(value) {
  return value ? <time dateTime={value}>{clock.format(new Date(value))}</time> : "—";
}

function Receipt({ row }) {
  const record = row.kind === "reset" ? "User" : "Follow-up";
  return (
    <details className="mail-row">
      <summary className="mail-grid">
        <strong>{types[row.kind] || "Unlinked email"}</strong>
        <span>{row.record_id ? record + " #" + row.record_id : "No linked record"}</span>
        <span className="mail-state">
          <span className="mail-badge" data-status={row.status}>{statuses[row.status] || row.status}</span>
          {row.error_at && <b>Error</b>}
          {row.complaint_at && <b>Complaint</b>}
        </span>
        {timestamp(row.last_activity)}
        <ChevronDown size={19} aria-hidden="true" />
      </summary>
      <dl>
        <div><dt>Sent</dt><dd>{timestamp(row.sent_at)}</dd></div>
        <div><dt>Latest sending error</dt><dd>{timestamp(row.error_at)}</dd></div>
        <div><dt>Complaint</dt><dd>{timestamp(row.complaint_at)}</dd></div>
      </dl>
    </details>
  );
}

export default function MailDelivery({ remindersOnly = false }) {
  const [kind, setKind] = useState(remindersOnly ? "reminder" : "");
  const [status, setStatus] = useState("");
  const [activity, setActivity] = useState("");
  const [page, setPage] = useState(1);
  const [refresh, setRefresh] = useState(0);
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    const params = new URLSearchParams({ page });
    if (kind) params.set("kind", kind);
    if (status) params.set("status", status);
    if (activity) params.set("activity", activity);
    setResult(null);
    setError("");
    api("mail/deliveries?" + params, { signal: controller.signal })
      .then(data => { if (!controller.signal.aborted) setResult(data); })
      .catch(err => { if (!controller.signal.aborted) setError(err.message); });
    return () => controller.abort();
  }, [kind, status, activity, page, refresh]);

  return (
    <div className="mail-page">
      <div className="heading">
        <h1>Mail Delivery</h1>
        <button onClick={() => setRefresh(value => value + 1)}><RefreshCw size={16} /> Refresh</button>
      </div>
      <section className="card tablecard" aria-label="Email delivery records">
        <div className="mail-filters">
          <label>Mail type
            <select disabled={remindersOnly} value={kind} onChange={e => { setKind(e.target.value); setPage(1); }}>
              <option value="">All mail types</option>
              {Object.entries(types).map(([key, name]) => <option key={key} value={key}>{name}</option>)}
            </select>
          </label>
          <label>Delivery status
            <select value={status} onChange={e => { setStatus(e.target.value); setPage(1); }}>
              <option value="">All statuses</option>
              {Object.entries(statuses).map(([key, name]) => <option key={key} value={key}>{name}</option>)}
            </select>
          </label>
          <label>Activity
            <select value={activity} onChange={e => { setActivity(e.target.value); setPage(1); }}>
              <option value="">All activity</option>
              <option value="error">Sending errors</option>
              <option value="complaint">Complaints</option>
            </select>
          </label>
          <small>Local time · {clock.resolvedOptions().timeZone}</small>
        </div>
        <div className="mail-grid mail-head" aria-hidden="true">
          <span>Mail type</span><span>Related record</span><span>Delivery status</span><span>Last activity ↓</span>
        </div>
        {error && <p role="alert">{error}</p>}
        {!error && !result && <p className="empty" role="status">Loading mail records…</p>}
        {result?.items.length === 0 && <p className="empty">No mail records found.</p>}
        {result?.items.map((row, index) => <Receipt key={index} row={row} />)}
        {result && <footer>
          <button disabled={page === 1} onClick={() => setPage(page - 1)}>Previous</button>
          <span>Page {page}</span>
          <button disabled={!result.has_more} onClick={() => setPage(page + 1)}>Next</button>
        </footer>}
      </section>
    </div>
  );
}
