import React, { useRef, useState } from "react";
import { Sparkles, Send } from "lucide-react";
import { write } from "../../app/api";
export default function ChatPanel({ context }) {
  const [items, set] = useState([]),
    [busy, loading] = useState(false),
    [draft, input] = useState(""),
    [error, fail] = useState("");
  const id = useRef(crypto.randomUUID());
  const pending = useRef(null);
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
    <>
      <h1>AI assistant</h1>
      <section className="card">
        <Sparkles />
        <p>Search HCPs, review interactions or schedule a follow-up.</p>
        {items.map((m, i) => (
          <article key={i}>
            <b>You</b>
            <p>{m.prompt}</p>
            <b>Fieldwork assistant</b>
            <p>{m.reply}</p>
          </article>
        ))}
        <form onSubmit={send}>
          <label>
            Message
            <textarea
              required
              maxLength={4000}
              value={draft}
              onChange={(e) => input(e.target.value)}
            />
          </label>
          <small>Sending a request can create or update CRM records.</small>
          <button className="primary" disabled={busy}>
            <Send size={16} />
            {busy ? "Working…" : "Confirm and send"}
          </button>
          {error && <p role="alert">{error}</p>}
        </form>
      </section>
    </>
  );
}
