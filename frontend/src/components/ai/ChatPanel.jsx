import React, { useEffect, useRef, useState } from "react";
import { Send, Sparkles, History } from "lucide-react";
import { write } from "../../app/api";
import "./ChatPanel.css";

export default function ChatPanel({ context }) {
  const [items, set] = useState([]),
    [busy, loading] = useState(false),
    [draft, input] = useState(""),
    [error, fail] = useState("");
  const id = useRef(crypto.randomUUID());
  const pending = useRef(null);
  const thread = useRef(null);
  const composer = useRef(null);
  useEffect(() => {
    thread.current.scrollTop = thread.current.scrollHeight;
  }, [items, busy]);
  async function send(e) {
    e.preventDefault();
    if (!draft.trim() || busy) return;
    const prompt = draft;
    if (pending.current?.prompt !== prompt)
      pending.current = { prompt, key: crypto.randomUUID() };
    loading(true);
    fail("");
    try {
      const r = await write(
        "chat",
        {
          message: context
            ? JSON.stringify({ selected_hcp: context, request: prompt })
            : prompt,
          conversation_id: id.current,
        },
        "POST",
        { "Idempotency-Key": pending.current.key },
      );
      set([...items, { prompt, reply: r.reply }]);
      input("");
      pending.current = null;
    } catch (e) {
      fail(e.message);
    } finally {
      loading(false);
    }
  }
  return (
    <div className="assistant">
      <div className="assistant-heading">
        <h1><Sparkles aria-hidden="true" /> AI Assistant</h1>
        <a href="#/account/history"><History size={18} /> Last 24 hours</a>
      </div>
      <section className="card assistant-card">
        {context && <strong>HCP #{context.id} · {context.name}</strong>}
        <div ref={thread} className="assistant-thread" role="log" aria-label="Conversation">
          {!items.length && !busy && <div className="assistant-start">
            <h2>What would you like to do?</h2>
            {["Find HCPs by specialty", "Show recent interactions", "Schedule a follow-up"].map(label =>
              <button key={label} type="button" onClick={() => {
                input(label + " ");
                composer.current.focus();
              }}>{label}</button>
            )}
          </div>}
          {items.map((m, i) => (
            <div key={i}>
              <div className="assistant-message mine"><b>You</b><p>{m.prompt}</p></div>
              <div className="assistant-message"><b>SVR Assistant</b><p>{m.reply}</p></div>
            </div>
          ))}
          {busy && <p role="status">Working on your request…</p>}
        </div>
        <form onSubmit={send}>
          <textarea ref={composer} required maxLength={4000} disabled={busy}
            aria-label="Message" placeholder="Ask about an HCP, interaction or follow-up…"
            value={draft} onChange={e => input(e.target.value)} />
          <div className="assistant-actions">
            <small>Sending can create or update CRM records.</small>
            <button className="primary" disabled={busy || !draft.trim()}>
              <Send size={17} /> {busy ? "Working…" : "Confirm and send"}
            </button>
          </div>
          {error && <p role="alert">{error}</p>}
        </form>
      </section>
    </div>
  );
}
