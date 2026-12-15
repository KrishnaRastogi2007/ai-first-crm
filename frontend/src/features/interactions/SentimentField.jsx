import React, { useEffect, useRef, useState } from "react";
import { api } from "../../app/api";
import { formatLabel } from "../../utils/formatLabel";

const reasons = {
  positive: "The HCP expressed a favorable opinion.",
  negative: "The HCP expressed dissatisfaction or concern.",
  neutral: "The HCP expressed no clear preference.",
  mixed: "The HCP expressed both praise and concerns.",
};

export default function SentimentField({ notes, outcomes, value, onChange }) {
  const request = useRef(null);
  const [loading, setLoading] = useState(false);
  const [message, setMessage] = useState("");
  const [suggestion, setSuggestion] = useState(null);
  const tooLong = notes.length + outcomes.length > 12000;

  useEffect(() => {
    setLoading(false);
    setMessage("");
    setSuggestion(null);
    return () => request.current?.abort();
  }, [notes, outcomes, value]);

  async function suggest() {
    const controller = new AbortController();
    request.current = controller;
    setLoading(true);
    setMessage("");
    setSuggestion(null);
    try {
      const result = await api("interactions/sentiment", {
        method: "POST",
        body: JSON.stringify({ notes, outcomes }),
        signal: AbortSignal.any([controller.signal, AbortSignal.timeout(20000)]),
      });
      if (controller.signal.aborted) return;
      if (result.suggestion) setSuggestion(result.suggestion);
      else setMessage("No clear HCP feedback found. Choose manually or leave unspecified.");
    } catch (error) {
      if (!controller.signal.aborted) setMessage(error.status === 429
        ? "Too many requests. Try again in a minute or select manually."
        : "Suggestion unavailable. You can still select manually and save.");
    } finally {
      if (!controller.signal.aborted) setLoading(false);
    }
  }

  return <fieldset>
    <legend>Observed sentiment</legend>
    <label>HCP feedback
      <select value={value} onChange={event => onChange(event.target.value)}>
        <option value="">Unspecified</option>
        {Object.keys(reasons).map(key => <option key={key} value={key}>{formatLabel(key)}</option>)}
      </select>
    </label>
    <p>{tooLong ? "Select manually for notes and outcomes over 12,000 characters."
      : "Suggest sends discussion notes and outcomes to Groq. Check the quote before accepting."}</p>
    <button type="button" onClick={suggest} disabled={loading || tooLong || !(notes.trim() || outcomes.trim())}>
      {loading ? "Checking feedback..." : "Suggest sentiment"}
    </button>
    <div aria-live="polite">
      {message && <p>{message}</p>}
      {suggestion && <>
        <p><strong>AI suggestion - {formatLabel(suggestion.value)}</strong></p>
        <p>{reasons[suggestion.value]}</p>
        <blockquote>{suggestion.quote}</blockquote>
        <button type="button" onClick={() => { onChange(suggestion.value); setSuggestion(null); }}>
          Accept suggestion
        </button>
        <button type="button" onClick={() => setSuggestion(null)}>Dismiss</button>
      </>}
    </div>
  </fieldset>;
}
