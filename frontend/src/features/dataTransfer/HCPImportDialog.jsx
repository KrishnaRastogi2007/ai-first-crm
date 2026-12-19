import React, { useEffect, useRef, useState } from "react";
import { Download, Upload } from "lucide-react";
import { api } from "../../app/api";
import { downloadFile } from "./downloadFile";
import "./dataTransfer.css";

const template = "name,email,phone,organization,registration_number,registration_source,specializations\r\n";

export default function HCPImportDialog({ onClose, onImported, selfAssigned }) {
  const dialog = useRef(null);
  const [file, setFile] = useState(null);
  const [assignedTo, setAssignedTo] = useState("");
  const [result, setResult] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => { dialog.current?.showModal(); }, []);

  function reset() { setResult(null); setError(""); }
  async function submit(preview) {
    if (!file || busy) return;
    if (file.size > 5 * 1024 * 1024 || !/\.(csv|xlsx)$/i.test(file.name)) {
      setError("Choose a CSV or .xlsx file of up to 5 MB."); return;
    }
    if (assignedTo && (!/^\d+$/.test(assignedTo) || Number(assignedTo) < 1 || Number(assignedTo) > 2147483647)) {
      setError("Enter a valid field representative ID."); return;
    }
    setBusy(true); setError("");
    try {
      const body = new FormData(); body.append("file", file);
      const params = new URLSearchParams({ preview: String(preview) });
      if (!selfAssigned && assignedTo) params.set("assigned_to", assignedTo);
      const response = await api(`hcps/import?${params}`, { method: "POST", body });
      setResult(response);
      if (!preview) onImported();
    } catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }

  return <dialog ref={dialog} className="transfer-dialog" aria-labelledby="hcp-import-title" onCancel={event => { event.preventDefault(); if (!busy) onClose(); }}>
    <header className="transfer-heading"><div><h2 id="hcp-import-title">Bulk import HCPs</h2><p>Upload up to 2,000 doctors per file.</p></div><button type="button" disabled={busy} onClick={onClose}>Close</button></header>
    <div className="transfer-instructions">
      <button type="button" onClick={() => downloadFile(new Blob(["\uFEFF", template], { type: "text/csv;charset=utf-8" }), "hcp_import_template.csv")}><Download size={16} /> Download CSV template</button>
      <p>Name and Gmail address are required. Phone, organization, registration details and specializations are optional. Use existing specialization names separated by semicolons. Excel imports read the first worksheet. Format phone cells as text to preserve leading zeroes and country codes.</p>
    </div>
    <form className="transfer-form" onSubmit={event => { event.preventDefault(); submit(true); }}>
      <label>CSV or Excel file<input type="file" accept=".csv,.xlsx" required disabled={busy} onChange={event => { setFile(event.target.files?.[0] ?? null); reset(); }} /></label>
      {selfAssigned ? <p>Imported HCPs will be assigned to your account automatically.</p> : <label>Assign to field representative (optional)<input type="number" min="1" max="2147483647" placeholder="User ID — leave blank for unassigned" value={assignedTo} disabled={busy} onChange={event => { setAssignedTo(event.target.value); reset(); }} /></label>}
      <button className="transfer-validate" type="submit" disabled={!file || busy}><Upload size={19} /> {busy ? "Processing…" : "Validate file"}</button>
    </form>
    {error && <p className="transfer-error" role="alert">{error}</p>}
    {result && <section className="transfer-results" aria-live="polite">
      <h3>{result.preview ? "Validation results" : "Import complete"}</h3>
      <div className="transfer-counts">
        <div><strong>{result.total}</strong><span>Total rows</span></div>
        <div><strong>{result.preview ? result.valid : result.imported}</strong><span>{result.preview ? "Ready to import" : "Imported"}</span></div>
        <div><strong>{result.skipped}</strong><span>Duplicates skipped</span></div>
        <div><strong>{result.invalid}</strong><span>Invalid rows</span></div>
      </div>
      {result.issues.length > 0 && <div className="transfer-issues"><table><thead><tr><th>Sheet row</th><th>Status</th><th>Reason</th></tr></thead><tbody>{result.issues.map(issue => <tr key={issue.row}><td>{issue.row}</td><td>{issue.status}</td><td>{issue.reason}</td></tr>)}</tbody></table></div>}
      {result.preview && <><p>Duplicates and invalid rows will be skipped. The CRM rechecks duplicates when importing.</p><button className="primary" type="button" disabled={!result.valid || busy} onClick={() => submit(false)}>{busy ? "Importing…" : `Import ${result.valid} valid HCPs`}</button></>}
    </section>}
  </dialog>;
}
