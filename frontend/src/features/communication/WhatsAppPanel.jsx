import React, { useEffect, useState } from "react";
import TemplateEditor from "./TemplateEditor";
import { api, write } from "../../app/api";

const base = "v2/whatsapp";

export default function WhatsAppPanel({ hcpId, admin }) {
  const [expanded, expand] = useState(false);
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
    if (!expanded) return;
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
  }, [expanded, reload, hcpId]);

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
  return <section>
    <button type="button" disabled={busy} aria-expanded={expanded} onClick={() => expand(!expanded)}>WhatsApp</button>
    {expanded && <fieldset disabled={busy || loading}>
      <legend>WhatsApp message</legend>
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
      {preview && <><p>To {preview.phone}</p><p className="compliance-remark">{preview.message}</p>
        <button type="button" onClick={() => run(async () => {
          const result = await write(path + "/open", { template_id: Number(selected),
            fingerprint: preview.fingerprint, request_id: preview.request_id });
          window.location.assign(result.url);
        })}>Open WhatsApp</button></>}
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
    </fieldset>}
  </section>;
}
