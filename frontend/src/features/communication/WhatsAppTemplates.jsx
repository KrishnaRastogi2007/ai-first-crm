import React, { useEffect, useState } from "react";
import { api } from "../../app/api";
import TemplateManager from "./TemplateManager";
import { saveTemplate, deleteTemplate } from "./templateApi";
import "./WhatsAppPanel.css";

export default function WhatsAppTemplates() {
  const [templates, setTemplates] = useState([]);
  const [fields, setFields] = useState(undefined);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [feedback, setFeedback] = useState("");
  const [reload, setReload] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError("");
    Promise.all([
      api("v2/whatsapp/templates", { signal: controller.signal }),
      api("v2/whatsapp/options", { signal: controller.signal }),
    ]).then(([items, options]) => {
      if (controller.signal.aborted) return;
      setTemplates(items);
      setFields(options.template_fields);
    }).catch(e => {
      if (!controller.signal.aborted) setError(e.message);
    }).finally(() => {
      if (!controller.signal.aborted) setLoading(false);
    });
    return () => controller.abort();
  }, [reload]);

  async function mutate(action, message) {
    setBusy(true);
    setError("");
    setFeedback("");
    try {
      await action();
      setFeedback(message);
      setLoading(true);
      setReload(value => value + 1);
      return true;
    } catch (e) {
      setError(e.message);
      return false;
    } finally {
      setBusy(false);
    }
  }

  const active = templates.filter(template => template.active).length;
  return <div className="whatsapp-panel whatsapp-templates-page">
    <header className="whatsapp-templates-header">
      <div><h1>WhatsApp Templates</h1><p>Manage reusable messages for individual and bulk WhatsApp.</p></div>
      <button type="button" disabled={loading || busy} onClick={() => setReload(value => value + 1)}>Refresh</button>
    </header>
    <div className="whatsapp-templates-counts" aria-label="Template totals">
      <div><strong>{templates.length}</strong><span>Total templates</span></div>
      <div><strong>{active}</strong><span>Active</span></div>
      <div><strong>{templates.length - active}</strong><span>Inactive</span></div>
    </div>
    {error && <p className="whatsapp-feedback whatsapp-error" role="alert">{error}</p>}
    {feedback && <p className="whatsapp-feedback" role="status">{feedback}</p>}
    {loading && <p role="status">Loading templates…</p>}
    <TemplateManager standalone templates={templates} fields={fields} disabled={loading || busy}
      save={(body, id) => mutate(() => saveTemplate(body, id), id ? "Template updated." : "Template created.")}
      remove={template => mutate(() => deleteTemplate(template), "Template deleted. Previous activity history is retained.")} />
  </div>;
}
