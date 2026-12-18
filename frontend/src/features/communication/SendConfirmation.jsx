import React, { useEffect, useRef, useState } from "react";

export default function SendConfirmation({ onConfirm }) {
  const dialog = useRef(null);
  const saving = useRef(false);
  const [reminder, setReminder] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    const element = dialog.current;
    element.showModal();
    return () => element.close();
  }, []);

  async function confirm(sent) {
    if (saving.current) return;
    saving.current = true;
    setBusy(true);
    setError("");
    try {
      await onConfirm(sent, sent && reminder);
    } catch (e) {
      setError(e.message);
    } finally {
      saving.current = false;
      setBusy(false);
    }
  }

  return <dialog className="whatsapp-confirmation" ref={dialog} aria-labelledby="whatsapp-confirm-title"
    onCancel={e => { e.preventDefault(); confirm(false); }}>
    <h3 id="whatsapp-confirm-title">Did you send the WhatsApp message?</h3>
    <label className="whatsapp-check-row"><input type="checkbox" checked={reminder} disabled={busy}
      onChange={e => setReminder(e.target.checked)} /> Create a follow-up for me in 3 days</label>
    <div>
      <button type="button" className="whatsapp-primary" disabled={busy} onClick={() => confirm(true)}>Yes, sent</button>
      <button type="button" disabled={busy} onClick={() => confirm(false)}>Cancel · mark abandoned</button>
    </div>
    {error && <p role="alert">{error}</p>}
  </dialog>;
}
