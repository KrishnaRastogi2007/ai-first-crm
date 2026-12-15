import React, { useEffect, useState } from "react";
import { api } from "../../app/api";

function questionText(question) {
  try {
    const data = JSON.parse(question);
    if (data?.selected_hcp?.id && typeof data.request === "string")
      return `HCP #${data.selected_hcp.id} · ${data.selected_hcp.name} — ${data.request}`;
  } catch {
    // Standalone chat stores plain text.
  }
  return question;
}

export default function ChatHistory() {
  const [items, setItems] = useState([]);
  const [next, setNext] = useState(null);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");

  async function load(before) {
    setBusy(true);
    setError("");
    try {
      const page = await api("chat/history" + (before ? "?before=" + before : ""));
      setItems(previous => before ? [...previous, ...page.items] : page.items);
      setNext(page.next);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  useEffect(() => {
    load();
    const timer = setInterval(() => {
      const cutoff = Date.now() - 86400000;
      setItems(rows => rows.filter(row => Date.parse(row.created_at) > cutoff));
    }, 30000);
    return () => clearInterval(timer);
  }, []);

  return (
    <div className="account-overview">
      <a href="#/account">Back to My Account</a>
      <h1>AI Assistant history</h1>
      <strong>Last 24 hours · Newest first</strong>
      {items.map(item => (
        <details className="card assistant-history" key={item.id}>
          <summary>
            <time dateTime={item.created_at}>{new Date(item.created_at).toLocaleString()}</time>
            {questionText(item.question)}
          </summary>
          <div className="assistant-message"><b>SVR Assistant</b><p>{item.reply}</p></div>
        </details>
      ))}
      {busy && <p role="status">Loading history…</p>}
      {error && <p role="alert">{error}</p>}
      {!items.length && !busy && !error && <p>No conversations in the last 24 hours.</p>}
      {(next || error) && <button disabled={busy} onClick={() => load(next)}>
        {error ? "Try again" : "Show older messages"}
      </button>}
    </div>
  );
}
