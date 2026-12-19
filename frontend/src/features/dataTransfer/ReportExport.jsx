import React, { useState } from "react";
import { Download } from "lucide-react";
import { api } from "../../app/api";
import { downloadFile } from "./downloadFile";
import "./dataTransfer.css";

function dates(filters) {
  if (filters.mode === "range") return [filters.from_date, filters.to_date];
  const [year, month] = filters.month.split("-").map(Number);
  const end = new Date(Date.UTC(year, month, 0)).toISOString().slice(0, 10);
  return [`${filters.month}-01`, end];
}

export default function ReportExport({ filters, personal }) {
  const [report, setReport] = useState("interactions");
  const [format, setFormat] = useState("xlsx");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState(false);
  const [from_date, to_date] = dates(filters);

  async function download(event) {
    event.preventDefault(); setBusy(true); setMessage(""); setError(false);
    try {
      const blob = await api(`reports/export?${new URLSearchParams({ report, format, from_date, to_date })}`, { responseType: "blob" });
      downloadFile(blob, `${report}_${from_date}_${to_date}.${format}`);
      setMessage("Report downloaded.");
    } catch (err) { setError(true); setMessage(err.message); }
    finally { setBusy(false); }
  }

  return <section className="analytics-export-panel">
    <div><h2>Export reports</h2><p>{from_date} to {to_date} (UTC) · {personal ? "Your interactions, samples and assigned follow-ups" : "All accessible records in the selected period"}. Follow-ups use their due date.</p></div>
    <form onSubmit={download} className="analytics-export-form">
      <label>Report<select value={report} disabled={busy} onChange={event => setReport(event.target.value)}><option value="interactions">Interactions</option><option value="samples">Sample distribution</option><option value="followups">Follow-ups</option><option value="combined">Combined report (all three)</option></select></label>
      <label>File format<select value={format} disabled={busy} onChange={event => setFormat(event.target.value)}><option value="xlsx">Excel (.xlsx)</option><option value="csv">CSV (.csv)</option><option value="pdf">PDF (.pdf)</option></select></label>
      <button type="submit" disabled={busy}><Download size={17} /> {busy ? "Preparing report…" : "Download report"}</button>
    </form>
    {message && <p role={error ? "alert" : "status"} className={error ? "transfer-export-error" : ""}>{message}</p>}
  </section>;
}
