import React, { useEffect, useState } from "react";
import SendConfirmation from "./SendConfirmation";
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
  const [pending, setPending] = useState(null);
  const [brochures, setBrochures] = useState([]);
  const [productId, setProductId] = useState("");
  const product = brochures.find(item => String(item.id) === productId);
  const selection = product ? { product_id: product.id, product_version: product.version } : {};
  const [templates, setTemplates] = useState([]);
  const [selected, select] = useState("");
  const [aiEnabled, setAiEnabled] = useState(false);
  const [draft, setDraft] = useState(null);
  const [preview, setPreview] = useState(null);
  const [error, report] = useState("");
  const [busy, setBusy] = useState(false);
  const [reload, refresh] = useState(0);
  const template = templates.find(item => String(item.id) === selected);
  useEffect(() => {
    setLoading(true);
    report("");
    setPreview(null);
    setDraft(null);
    const controller = new AbortController();
    Promise.all([
      api(base + "/brochures", { signal: controller.signal }),
      api(base + "/templates", { signal: controller.signal }),
      api(base + "/hcps/" + hcpId + "/activities", { signal: controller.signal }),
      api(base + "/options", { signal: controller.signal }).catch(() => null),
    ]).then(([products, items, activities, options]) => {
      if (controller.signal.aborted) return;
      setAiEnabled(options?.ai_draft_enabled === true);
      setBrochures(products);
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
      if ([403, 404, 409].includes(e.status)) { setPreview(null); setDraft(null); }
      report(e.message);
    }
    finally { setBusy(false); }
  }
  const path = base + "/hcps/" + hcpId;
  async function openWhatsApp(endpoint, payload) {
    const tab = window.open("about:blank", "_blank");
    if (!tab) throw new Error("Allow pop-ups to open WhatsApp, then try again.");
    tab.opener = null;
    try {
      const result = await write(path + endpoint, { ...payload, ...selection });
      tab.location.replace(result.url);
      setPending(result.activity_id);
      setDraft(null);
      setPreview(null);
    } catch (error) {
      tab.close();
      throw error;
    }
  }
  return <section className="whatsapp-panel">
    <p className="whatsapp-recipient"><WhatsAppIcon /> {hcpName}</p>
    <fieldset disabled={busy || loading}>
      <legend>Compose message</legend>
      {loading && <p role="status">Loading templates and activity...</p>}
      {!loading && !error && !templates.length && <p>No active templates available.</p>}
      <label>Template<select value={selected} onChange={e => { select(e.target.value); setPreview(null); }}>
        {templates.map(t => <option key={t.id} value={t.id}>{t.name}{t.active ? "" : " (inactive)"}</option>)}
      </select></label>
      <label>Product brochure (optional)
        <select value={productId} onChange={e => {
          setProductId(e.target.value); setPreview(null);
          if (draft) setDraft({ ...draft, request_id: crypto.randomUUID() });
        }}>
          <option value="">No brochure</option>
          {brochures.map(item => <option key={item.id} value={item.id}>{item.name} (ID {item.id})</option>)}
        </select>
      </label>
      <button type="button" disabled={!template?.active} onClick={() => run(async () => {
        setDraft(null);
        setPreview(null);
        const result = await api(path + "/preview?" + new URLSearchParams({ template_id: selected, ...selection }));
        setPreview({ ...result, request_id: crypto.randomUUID() });
      })}>Preview message</button>
      {aiEnabled && <button type="button" onClick={() => run(async () => {
        const result = await write(path + "/draft", {});
        setPreview(null);
        setDraft({ ...result, request_id: crypto.randomUUID() });
      })}>{"\u2728"} Draft with AI</button>}
      {busy && <p role="status">Working...</p>}
      {draft && <div className="whatsapp-preview">
        <strong>To {draft.phone}</strong>
        <label>Review and edit your AI draft
          <textarea rows={6} maxLength={1500} value={draft.message}
            onChange={event => setDraft({ ...draft, message: event.target.value,
              request_id: crypto.randomUUID() })} />
        </label>
        {product && <p>{product.name} brochure: {product.brochure_url}</p>}
        <button type="button" className="whatsapp-row-action" disabled={!draft.message.trim()}
          onClick={() => run(async () => {
            await openWhatsApp("/draft/open", {
              message: draft.message, recipient_token: draft.recipient_token,
              request_id: draft.request_id,
            });
          })}>Open WhatsApp</button>
      </div>}
      {preview && <div className="whatsapp-preview"><strong>To {preview.phone}</strong><p>{preview.message}</p>
        <button type="button" onClick={() => run(async () => {
          await openWhatsApp("/open", { template_id: Number(selected),
            fingerprint: preview.fingerprint, request_id: preview.request_id });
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
          {new Date(item.created_at).toLocaleString()} - {item.actor_name || "CRM user"} · {({ click_to_chat_requested: "Link requested", sent: "Marked as sent", sent_with_followup: "Marked as sent with follow-up", abandoned: "Abandoned" })[item.event]} {item.template_id === null ? "(AI draft)" : `(template ${item.template_id}, version ${item.template_version})`}
          {item.is_own && item.event === "click_to_chat_requested" && <button type="button" onClick={() => setPending(item.id)}>Confirm status</button>}
        </li>)}</ul> : <p>No link requests recorded.</p>}
      </details>
      {error && <p role="alert">{error} <button type="button" onClick={() => refresh(n => n + 1)}>Reload panel</button></p>}
    </fieldset>
    {pending && <SendConfirmation key={pending} onConfirm={async (sent, reminder) => {
      await write(path + "/activities/" + pending + "/confirm", { sent, create_followup: reminder });
      setPending(null);
      refresh(n => n + 1);
    }} />}
  </section>;
}
