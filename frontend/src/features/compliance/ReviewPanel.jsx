import React, { useEffect, useState } from "react";
import { api, write } from "../../app/api";
import "./compliance.css";

export default function ReviewPanel({ id, editable, onSave }) {
  const path = `interactions/${id}/compliance`;
  const [review, setReview] = useState(null);
  const [status, setStatus] = useState("pending_review");
  const [remark, setRemark] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let active = true;
    api(path).then(result => {
      if (!active) return;
      setReview(result);
      setStatus(result.status);
      setRemark(result.remark);
    }).catch(e => { if (active) setError(e.message); });
    return () => { active = false; };
  }, [path]);

  async function submit(event) {
    event.preventDefault();
    setError("");
    setBusy(true);
    try {
      setReview(await write(path, { status, remark }, "PUT"));
      onSave();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  return <section className="card compliance-panel">
    <h3>Compliance review</h3>
    {error && <p role="alert">{error}</p>}
    {review && <>
      <p><strong data-review={review.status}>{review.status.replaceAll("_", " ")}</strong>
        {review.updated_at && <small> · {review.reviewer || "Former user"} · {new Date(review.updated_at).toLocaleString()}</small>}
      </p>
      {editable ? <form onSubmit={submit}>
        <label>Review status<select value={status} onChange={e => setStatus(e.target.value)}>
          <option value="pending_review">Pending Review</option>
          <option value="verified">Verified</option>
          <option value="flagged">Flagged</option>
        </select></label>
        <label>Internal remark<textarea value={remark} onChange={e => setRemark(e.target.value)}
          maxLength={4000} required={status === "flagged"} /></label>
        <button className="primary" disabled={busy}>Save review</button>
      </form> : <p className="compliance-remark">{review.remark || "No internal remark."}</p>}
    </>}
  </section>;
}
