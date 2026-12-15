import React, { useEffect, useState } from "react";
import { api, write } from "../../app/api";
import "./compliance.css";

function ProductReview({ product, onSave, busy }) {
  const [remark, setRemark] = useState(product.remark);
  return <form onSubmit={e => {
    e.preventDefault();
    onSave(e.nativeEvent.submitter.value, remark);
  }}>
    <label>Compliance remark<textarea value={remark} onChange={e => setRemark(e.target.value)} maxLength={4000} /></label>
    <div className="compliance-filters">
      <button className="primary" disabled={busy} value="approved">Approve</button>
      <button disabled={busy} value="rejected">Reject</button>
    </div>
  </form>;
}

export default function Products({ admin }) {
  const [page, setPage] = useState(1);
  const [version, refresh] = useState(0);
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let active = true;
    setResult(null);
    api(`products?page=${page}`)
      .then(data => { if (active) setResult(data); })
      .catch(e => { if (active) setError(e.message); });
    return () => { active = false; };
  }, [page, version]);

  async function save(path, values, method) {
    setBusy(true);
    setError("");
    try {
      await write(path, values, method);
      refresh(value => value + 1);
      return true;
    } catch (e) {
      setError(e.message);
      return false;
    } finally {
      setBusy(false);
    }
  }

  return <div className="compliance-page">
    <h1>Products</h1>
    {error && <p role="alert">{error}</p>}
    {admin && <details className="card compliance-panel">
      <summary>Add product</summary>
      <form onSubmit={async e => {
        e.preventDefault();
        const form = e.currentTarget;
        const product = Object.fromEntries(new FormData(form));
        product.brochure_url ||= null;
        if (await save("products", product, "POST")) {
          form.reset();
          setPage(1);
        }
      }}>
        <label>Name<input name="name" required maxLength={150} /></label>
        <label>Pricing<input name="pricing" maxLength={150} /></label>
        <label>Dosage or specifications<textarea name="specifications" maxLength={6000} /></label>
        <label>Brochure URL<input name="brochure_url" type="url" maxLength={2048} /></label>
        <button className="primary" disabled={busy}>Add for review</button>
      </form>
    </details>}
    {!result && !error && <p role="status">Loading catalog…</p>}
    {result?.items.length === 0 && <p className="card">No products have been added.</p>}
    {result?.items.map(product => <details className="card compliance-panel" key={product.id}>
      <summary><strong>{product.name}</strong> · <span data-review={product.status}>{product.status.replaceAll("_", " ")}</span></summary>
      <dl>
        <dt>Pricing</dt><dd>{product.pricing || "Not provided"}</dd>
        <dt>Dosage or specifications</dt><dd className="compliance-remark">{product.specifications || "Not provided"}</dd>
      </dl>
      {product.brochure_url && <a href={product.brochure_url} target="_blank" rel="noreferrer">View brochure</a>}
      {admin ? <p className="compliance-remark">{product.remark}</p> :
       <ProductReview product={product} busy={busy}
         onSave={(status, remark) => save(`products/${product.id}/compliance`, { status, remark }, "PUT")} />}
    </details>)}
    {result && <div className="compliance-filters">
      <button disabled={page === 1} onClick={() => setPage(page - 1)}>Previous</button>
      <span>Page {page}</span>
      <button disabled={!result.has_more} onClick={() => setPage(page + 1)}>Next</button>
    </div>}
  </div>;
}
