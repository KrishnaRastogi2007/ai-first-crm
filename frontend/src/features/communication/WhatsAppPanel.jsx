import React, { useEffect, useState } from "react";
import WhatsAppActivity from "./WhatsAppActivity";
import SendConfirmation from "./SendConfirmation";
import TemplateManager from "./TemplateManager";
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
  const [templateFields, setTemplateFields] = useState(undefined);
  const [templates, setTemplates] = useState([]);
  const [selected, select] = useState("");
  const [aiEnabled, setAiEnabled] = useState(null);
  const [languages, setLanguages] = useState([]);
  const [language, setLanguage] = useState("");
  const [detailedContext, setDetailedContext] = useState(false);
  const [sources, setSources] = useState([]);
  const [sourceId, setSourceId] = useState("");
  const [sourceError, setSourceError] = useState("");
  const [sourceLoading, setSourceLoading] = useState(false);
  const [draft, setDraft] = useState(null);
  const [preview, setPreview] = useState(null);
  const [feedback, setFeedback] = useState("");
  const [error, report] = useState("");
  const [busy, setBusy] = useState(false);
  const [reload, refresh] = useState(0);
  const activeTemplates = templates.filter(item => item.active);
  const template = activeTemplates.find(item => String(item.id) === selected);
  useEffect(() => {
    setLoading(true);
    setAiEnabled(null);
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
      setAiEnabled(options?.ai_draft_enabled ?? null);
      setTemplateFields(options?.template_fields);
      const available = options?.draft_languages ?? [];
      setLanguages(available);
      setLanguage(previous => available.includes(previous) ? previous : options?.default_language ?? "");
      setBrochures(products);
      setHistory(activities);
      setTemplates(items);
      const active = items.filter(t => t.active);
      select(previous => active.some(t => String(t.id) === previous) ? previous : String(active[0]?.id ?? ""));
    }).catch(e => { if (!controller.signal.aborted) report(e.message); }).finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [reload, hcpId]);

  useEffect(() => {
    if (!detailedContext) return;
    const controller = new AbortController();
    setSourceLoading(true);
    setSourceError("");
    api(base + "/hcps/" + hcpId + "/draft-sources", { signal: controller.signal })
      .then(items => {
        if (controller.signal.aborted) return;
        setSources(items);
        setSourceId(previous => items.some(item => String(item.id) === previous) ? previous : "");
      })
      .catch(e => {
        if (controller.signal.aborted) return;
        setSourceError(e.message);
        setSources([]);
        setSourceId("");
      })
      .finally(() => { if (!controller.signal.aborted) setSourceLoading(false); });
    return () => controller.abort();
  }, [detailedContext, hcpId, reload]);

  async function run(action) {
    setBusy(true);
    setFeedback("");
    report("");
    try { await action(); return true; } catch (e) {
      if ([403, 404, 409].includes(e.status)) { setPreview(null); setDraft(null); }
      report(e.message);
      return false;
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
      {!loading && !error && !templates.some(item => item.active) && <p>No active templates available.</p>}
      <div className="whatsapp-fields">
        <label>Template<select value={selected} onChange={e => { select(e.target.value); setPreview(null); }}>
          {activeTemplates.map(t => <option key={t.id} value={t.id}>{t.name} (ID {t.id})</option>)}
        </select></label>
        <label>Product brochure (optional)
          <select value={productId} onChange={e => {
            setProductId(e.target.value);
            setPreview(null);
            setDraft(null);
          }}>
            <option value="">No brochure</option>
            {brochures.map(item => <option key={item.id} value={item.id}>{item.name} (ID {item.id})</option>)}
          </select>
        </label>
      </div>
      {aiEnabled && <div className="whatsapp-ai-settings">
        <h3>AI draft settings</h3>
        {languages.length > 0 && <label>
          AI draft language
          <select value={language} onChange={e => {
            setLanguage(e.target.value);
            setDraft(null);
          }}>
            {languages.map(name => <option key={name} value={name}>{name}</option>)}
          </select>
        </label>}
        <label className="whatsapp-check-row whatsapp-context-choice">
          <input type="checkbox" checked={detailedContext} onChange={e => {
            setDetailedContext(e.target.checked);
            setDraft(null);
          }} />
          <span><strong>Include detailed interaction context</strong>
            <small>Doctor name, meeting summary, notes, outcomes and consented voice transcript. Select only if authorized to share this information with the AI provider.</small>
          </span>
        </label>
        {detailedContext && <label>Interaction to use
          <select value={sourceId} disabled={sourceLoading} onChange={e => {
            setSourceId(e.target.value);
            setDraft(null);
          }}>
            <option value="">Latest accessible interaction</option>
            {sources.map(source => <option key={source.id} value={source.id}>
              ID {source.id} · {source.subject} · {new Date(source.interaction_date).toLocaleDateString()}
            </option>)}
          </select>
          {sourceLoading && <small role="status">Loading interaction history...</small>}
          {sourceError && <small role="status">Could not load the list. Latest interaction will be used.</small>}
        </label>}
      </div>}
      <div className="whatsapp-actions whatsapp-compact-actions">
        <button type="button" className="whatsapp-row-action" disabled={!template?.active} onClick={() => run(async () => {
          setDraft(null);
          setPreview(null);
          const result = await api(path + "/preview?" + new URLSearchParams({ template_id: selected, ...selection }));
          setPreview({ ...result, request_id: crypto.randomUUID() });
        })}>Preview message</button>
        <button type="button" className="whatsapp-primary whatsapp-ai-button" disabled={aiEnabled !== true || (detailedContext && sourceLoading)} onClick={() => run(async () => {
          const result = await write(path + "/draft", {
            ...(language ? { language } : {}), detailed_context: detailedContext, ...selection,
            ...(detailedContext && sourceId ? { interaction_id: Number(sourceId) } : {}),
          });
          setPreview(null);
          setDraft({ ...result, request_id: crypto.randomUUID() });
        })}>{"\u2728"} Draft with AI</button>
      </div>
      {!loading && aiEnabled === false && <p className="whatsapp-empty">
        AI drafting is turned off on this server. Ask an admin to enable it.
      </p>}
      {!loading && aiEnabled === null && <p className="whatsapp-empty">
        Could not check AI draft availability.{" "}
        <button type="button" onClick={() => refresh(n => n + 1)}>Retry</button>
      </p>}
      {busy && <p role="status">Working...</p>}
      {draft && <div className="whatsapp-preview">
        {draft.has_prior_interaction === false && <p role="status">General introduction drafted because no accessible prior interaction was found.</p>}
        {draft.interaction_id && <p className="whatsapp-context-meta">Source interaction ID {draft.interaction_id}
          {draft.context_fields?.length > 0 && <> · Context used: {draft.context_fields.map(field => field.replaceAll("_", " ")).join(", ")}</>}
        </p>}
        {detailedContext && <p role="status">{draft.voice_transcript_included
          ? "Consented voice transcript included in AI context."
          : "No eligible voice transcript available. Used saved meeting details."}</p>}
        <h3>AI-generated message</h3>
        <strong>To {draft.phone}</strong>
        <label>Review and edit your AI draft
          <textarea rows={6} maxLength={1500} value={draft.message}
            onChange={event => setDraft({ ...draft, message: event.target.value,
              request_id: crypto.randomUUID() })} />
        </label>
        {product && <p>{product.name} brochure: {product.brochure_url}</p>}
        <button type="button" className="whatsapp-primary" disabled={!draft.message.trim()}
          onClick={() => run(async () => {
            await openWhatsApp("/draft/open", {
              message: draft.message, recipient_token: draft.recipient_token,
              request_id: draft.request_id,
            });
          })}>Open WhatsApp</button>
      </div>}
      {preview && <section className="whatsapp-preview" aria-label="Message preview">
        <h3>Message preview</h3>
        <p className="whatsapp-preview-recipient">To <strong>{hcpName}</strong> · {preview.phone}</p>
        <div className="whatsapp-message-body">{preview.message}</div>
        <button type="button" onClick={() => run(async () => {
          await openWhatsApp("/open", { template_id: Number(selected),
            fingerprint: preview.fingerprint, request_id: preview.request_id });
        })} className="whatsapp-primary">Open WhatsApp</button>
      </section>}
    </fieldset>
    {error && <div className="whatsapp-feedback whatsapp-error" role="alert">
      {error} <button type="button" onClick={() => refresh(n => n + 1)}>Reload panel</button>
    </div>}
    {feedback && <p className="whatsapp-feedback" role="status">{feedback}</p>}
    <WhatsAppActivity history={history} disabled={busy || loading} onConfirm={setPending} />
    {admin && <TemplateManager templates={templates} fields={templateFields} disabled={busy || loading}
      save={(body, id) => run(async () => {
        const saved = await write(base + "/templates" + (id ? "/" + id : ""), body, id ? "PUT" : "POST");
        if (saved.id) select(String(saved.id));
        setFeedback(id ? "Template updated." : "Template created.");
        refresh(n => n + 1);
      })}
      remove={template => run(async () => {
        await api(base + "/templates/" + template.id + "?version=" + template.version, { method: "DELETE" });
        setFeedback("Template deleted. Previous activity history is retained.");
        refresh(n => n + 1);
      })} />}
    {pending && <SendConfirmation key={pending} onConfirm={async (sent, reminder) => {
      await write(path + "/activities/" + pending + "/confirm", { sent, create_followup: reminder });
      setPending(null);
      setFeedback(sent
        ? (reminder ? "Message marked as sent. A follow-up is due in 3 days." : "Message marked as sent.")
        : "WhatsApp attempt marked as abandoned.");
      refresh(n => n + 1);
    }} />}
  </section>;
}
