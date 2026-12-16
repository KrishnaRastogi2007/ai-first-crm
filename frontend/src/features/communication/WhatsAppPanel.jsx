import React, { useEffect, useState } from "react";
import TemplateEditor from "./TemplateEditor";
import { api, write } from "../../app/api";

import "./WhatsAppPanel.css";

const base = "v2/whatsapp";

export function WhatsAppIcon() {
  return <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true" fill="currentColor">
    <path d="M12 2a9.8 9.8 0 0 0-8.6 14.5L2 22l5.6-1.5A9.8 9.8 0 1 0 12 2Zm0 17.8c-1.4 0-2.8-.4-4-1.1l-.3-.2-3.3.9.9-3.2-.2-.3A8 8 0 1 1 12 19.8Z"/>
    <path d="M9 7.7c-.2-.4-.3-.4-.6-.4h-.5c-.2 0-.5.1-.7.4-.3.3-.8.8-.8 2s.9 2.4 1 2.6c.1.2 1.7 2.8 4.3 3.8 2.1.8 2.6.5 3.1.5.5-.1 1.5-.7 1.7-1.3.2-.6.2-1.1.2-1.2-.1-.1-.3-.2-.5-.3l-1.8-.9c-.2-.1-.4-.1-.6.2l-.8.9c-.1.2-.3.2-.5.1a7 7 0 0 1-2-1.3 7 7 0 0 1-1.4-1.7c-.1-.2 0-.4.1-.5l.4-.4.2-.4c.1-.2 0-.3 0-.4Z"/>
  </svg>;
}

export default function WhatsAppPanel({ hcpId, hcpName, admin }) {
  const [loading, setLoading] = useState(true);
  const [history, setHistory] = useState([]);
  const [templates, setTemplates] = useState([]);
  const [selected, select] = useState("");
  const [preview, setPreview] = useState(null);
  const [error, report] = useState("");
  const [busy, setBusy] = useState(false);
  const [reload, refresh] = useState(0);
  const template = templates.find(item => String(item.id) === selected);
  useEffect(() => {
    setLoading(true);
    report("");
    setPreview(null);
    const controller = new AbortController();
    Promise.all([
      api(base + "/templates", { signal: controller.signal }),
      api(base + "/hcps/" + hcpId + "/activities", { signal: controller.signal }),
    ]).then(([items, activities]) => {
      if (controller.signal.aborted) return;
      setHistory(activities);
      setTemplates(items);
      select(previous => items.some(t => String(t.id) === previous) ? previous : String(items[0]?.id ?? ""));
    }).catch(e => { if (!controller.signal.aborted) report(e.message); }).finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [reload, hcpId]);

  async function run(action) {
    setBusy(true);
    report("");
    try { await action(); } catch (e) {
      if ([403, 404, 409].includes(e.status)) setPreview(null);
      report(e.message);
    }
    finally { setBusy(false); }
  }
  const path = base + "/hcps/" + hcpId;
  return <section className="whatsapp-panel">
    <p className="whatsapp-recipient"><WhatsAppIcon /> {hcpName}</p>
    <fieldset disabled={busy || loading}>
      <legend>Compose message</legend>
      {loading && <p role="status">Loading templates and activity...</p>}
      {!loading && !error && !templates.length && <p>No active templates available.</p>}
      <label>Template<select value={selected} onChange={e => { select(e.target.value); setPreview(null); }}>
        {templates.map(t => <option key={t.id} value={t.id}>{t.name}{t.active ? "" : " (inactive)"}</option>)}
      </select></label>
      <button type="button" disabled={!template?.active} onClick={() => run(async () => {
        setPreview(null);
        const result = await api(path + "/preview?template_id=" + selected);
        setPreview({ ...result, request_id: crypto.randomUUID() });
      })}>Preview message</button>
      {preview && <div className="whatsapp-preview"><strong>To {preview.phone}</strong><p>{preview.message}</p>
        <button type="button" onClick={() => run(async () => {
          const result = await write(path + "/open", { template_id: Number(selected),
            fingerprint: preview.fingerprint, request_id: preview.request_id });
          window.location.assign(result.url);
        })} className="whatsapp-row-action">Open WhatsApp</button></div>}
      {admin && <details><summary>Manage templates</summary>
        <TemplateEditor key={selected + "-" + reload} template={template} save={(body, edit) => run(async () => {
          const saved = await write(base + "/templates" + (edit ? "/" + selected : ""), body, edit ? "PUT" : "POST");
          if (saved.id) select(String(saved.id));
          setPreview(null); refresh(n => n + 1);
        })} />
      </details>}
      <details><summary>Recent WhatsApp activity</summary>
        {history.length ? <ul>{history.map(item => <li key={item.id}>
          {new Date(item.created_at).toLocaleString()} - {item.actor_name || "CRM user"} requested WhatsApp link (template {item.template_id}, version {item.template_version})
        </li>)}</ul> : <p>No link requests recorded.</p>}
      </details>
      {error && <p role="alert">{error} <button type="button" onClick={() => refresh(n => n + 1)}>Reload panel</button></p>}
    </fieldset>
  </section>;
}
