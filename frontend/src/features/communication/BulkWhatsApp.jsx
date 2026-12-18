import React, { useEffect, useState } from "react";
import { api, write } from "../../app/api";
import "./BulkWhatsApp.css";

const base = "v2/whatsapp";

export default function BulkWhatsApp({ config, hcpIds, onClose }) {
  const [templates, setTemplates] = useState([]);
  const [brochures, setBrochures] = useState([]);
  const [options, setOptions] = useState(null);
  const [template, setTemplate] = useState("");
  const [product, setProduct] = useState("");
  const [language, setLanguage] = useState("");
  const [source, setSource] = useState("template");
  const [draft, setDraft] = useState("");
  const [batchId] = useState(() => crypto.randomUUID());
  const [preview, setPreview] = useState(null);
  const [batch, setBatch] = useState(null);
  const [position, setPosition] = useState(0);
  const [opened, setOpened] = useState([]);
  const [confirmed, setConfirmed] = useState([]);
  const [followup, setFollowup] = useState(false);
  const [finished, setFinished] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const meta = config.mode === "meta_cloud";
  useEffect(() => {
    const controller = new AbortController();
    Promise.all(["templates", "brochures", "options"].map(path => api(`${base}/${path}`, { signal: controller.signal })))
      .then(([items, products, settings]) => {
        const active = items.filter(item => item.active);
        setTemplates(active);
        setTemplate(String(active[0]?.id ?? ""));
        setBrochures(products);
        setOptions(settings);
        setLanguage(settings.default_language);
      }).catch(e => { if (!controller.signal.aborted) setError(e.message); });
    return () => controller.abort();
  }, []);

  async function run(action) {
    setBusy(true);
    setError("");
    try { await action(); } catch (e) { setError(e.message); }
    finally { setBusy(false); }
  }
  function change(setter, value) {
    setter(value);
    setPreview(null);
  }
  function payload(previewOnly) {
    const brochure = brochures.find(item => String(item.id) === product);
    return { hcp_ids: hcpIds, batch_id: batchId, language, preview_only: previewOnly,
      ...(source === "template" ? { template_id: Number(template) } : { ai_base_draft: draft }),
      ...(!previewOnly && preview?.preview_token ? { preview_token: preview.preview_token } : {}),
      ...(brochure ? { product_id: brochure.id, product_version: brochure.version } : {}) };
  }
  async function prepare(previewOnly) {
    await run(async () => {
      const result = await write(`${base}/bulk/prepare`, payload(previewOnly));
      if (previewOnly) setPreview(result);
      else setBatch(result);
    });
  }
  function openNext() {
    const item = batch.items[position];
    // Exactly one user-initiated browser navigation per click.
    const tab = window.open("about:blank", "_blank");
    if (!tab) { setError("Allow popups to open WhatsApp, then try again."); return; }
    tab.opener = null;
    tab.location.href = item.url;
    setOpened(current => [...new Set([...current, item.activity_id])]);
    setPosition(current => current + 1);
    setError("");
  }
  function toggleConfirmed(id) {
    setConfirmed(current => current.includes(id) ? current.filter(value => value !== id) : [...current, id]);
  }
  async function confirmSent() {
    await run(async () => {
      await write(`${base}/bulk/confirm`, { batch_id: batch.batch_id, activity_ids: confirmed, create_followup: followup });
      setFinished(true);
    });
  }
  const current = batch?.items[position];
  const displayed = batch || preview;
  return <dialog open className="whatsapp-dialog whatsapp-bulk-dialog" aria-label="Bulk WhatsApp">
    <header className="whatsapp-bulk-header"><div><h2>Bulk WhatsApp</h2><p>{hcpIds.length} selected HCPs · {meta ? "Meta Cloud API" : "Click-to-chat queue"}</p></div>
      <button type="button" disabled={busy} onClick={onClose}>Close</button></header>
    {error && <p role="alert" className="whatsapp-bulk-error">{error}</p>}
    {!batch && <section className="whatsapp-bulk-settings">
      {!config.ready && <p role="alert">Meta credentials are unavailable. Ask an administrator to configure the provider.</p>}
      <label>Message source<select value={source} disabled={busy} onChange={e => change(setSource, e.target.value)}>
        <option value="template">Saved template</option><option value="draft">Reviewed AI base draft</option></select></label>
      {source === "template" ? <label>Template<select value={template} disabled={busy} onChange={e => change(setTemplate, e.target.value)}>
        {templates.map(item => <option value={item.id} key={item.id}>{item.name} (ID {item.id})</option>)}</select></label>
        : <label>Base message (use recipient placeholders for personalization)<textarea rows={5} maxLength={1500} value={draft}
          placeholder="Hi {{hcp_name}}, I would like to follow up. Thank you, {{rep_name}}." disabled={busy} onChange={e => change(setDraft, e.target.value)} /></label>}
      <label>Product brochure<select value={product} disabled={busy} onChange={e => change(setProduct, e.target.value)}>
        <option value="">No brochure</option>{brochures.map(item => <option key={item.id} value={item.id}>{item.name} (ID {item.id})</option>)}</select></label>
      <label>Message language<select value={language} disabled={busy} onChange={e => change(setLanguage, e.target.value)}>
        {options?.draft_languages.map(value => <option key={value}>{value}</option>)}</select></label>
      <small>Saved templates and reviewed drafts retain their original wording. Use message text in the selected language.</small>
      <button type="button" disabled={busy || !options || (source === "template" ? !template : !draft.trim())} onClick={() => prepare(true)}>Preview recipients</button>
    </section>}
    {displayed && <section className="whatsapp-bulk-summary">
      <h3>{displayed.items.length} valid · {displayed.skipped_hcps.length} skipped</h3>
      {displayed.skipped_hcps.length > 0 && <ul className="whatsapp-bulk-skips">{displayed.skipped_hcps.map(item => <li key={item.hcp_id}><strong>{item.name} (ID {item.hcp_id})</strong> — {item.reason}</li>)}</ul>}
      {!batch && <><div className="whatsapp-bulk-previews">{preview.items.map(item => <details key={item.hcp_id}><summary>{item.name} (ID {item.hcp_id})</summary><p>{item.message}</p></details>)}</div>
        {meta && <p>Direct messages require recipient opt-in and an eligible WhatsApp conversation window. Meta may reject free-text messages outside that window.</p>}
        <button type="button" className="whatsapp-bulk-primary" disabled={busy || !config.ready || !preview.items.length} onClick={() => prepare(false)}>
          {busy ? "Preparing…" : meta ? "Send Broadcast Now" : "Start rapid-fire queue"}</button></>}
    </section>}
    {batch && meta && <section><h3>Broadcast results</h3><ul className="whatsapp-bulk-results">{batch.items.map(item => <li key={item.hcp_id}><strong>{item.name}</strong><span>{item.event.replaceAll("_", " ")}</span></li>)}</ul><p>Submitted messages may receive delivery and read updates later.</p></section>}
    {batch && !meta && !finished && <section className="whatsapp-bulk-queue">
      <h3>{current ? `${position + 1} of ${batch.items.length}` : "Queue complete"}</h3>
      <progress value={position} max={batch.items.length || 1} />
      {current && <><strong>{current.name} (ID {current.hcp_id})</strong><div className="whatsapp-bulk-message">{current.message}</div>
        <div className="whatsapp-bulk-actions"><button type="button" className="whatsapp-bulk-primary" onClick={openNext}>Open &amp; Next</button>
          <button type="button" onClick={() => setPosition(value => value + 1)}>Skip</button></div></>}
      <h3>Confirm messages actually sent</h3>
      <div className="whatsapp-bulk-confirm-list">{batch.items.filter(item => opened.includes(item.activity_id)).map(item => <label key={item.activity_id}>
        <input type="checkbox" checked={confirmed.includes(item.activity_id)} onChange={() => toggleConfirmed(item.activity_id)} disabled={busy} /> {item.name} (ID {item.hcp_id})</label>)}</div>
      <label className="whatsapp-bulk-inline"><input type="checkbox" checked={followup} onChange={e => setFollowup(e.target.checked)} disabled={busy} /> Create 3-day follow-up</label>
      <button type="button" className="whatsapp-bulk-primary" disabled={busy || !!current || !confirmed.length} onClick={confirmSent}>Confirm Sent ({confirmed.length})</button>
    </section>}
    {finished && <p role="status">{confirmed.length} messages marked as sent{followup ? " with 3-day follow-ups" : ""}.</p>}
  </dialog>;
}
