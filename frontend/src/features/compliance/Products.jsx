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

const photoLimit = 3 * 1024 * 1024;

function encodePhoto(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result.split(",")[1]);
    reader.onerror = () => reject(new Error("Could not read the photo."));
    reader.readAsDataURL(file);
  });
}

function ProductForm({ product, busy, onSave }) {
  const [preview, setPreview] = useState("");
  const [photoError, setPhotoError] = useState("");

  async function submit(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const { photo, ...values } = Object.fromEntries(new FormData(form));
    setPhotoError("");
    if (photo.size > photoLimit) {
      setPhotoError("Choose a photo up to 3 MB.");
      return;
    }
    try {
      if (photo.size) values.photo = await encodePhoto(photo);
      values.brochure_url ||= null;
      if (await onSave(values)) {
        form.reset();
        setPreview("");
      }
    } catch (e) {
      setPhotoError(e.message);
    }
  }

  return <form onSubmit={submit}>
    <label>Product name<input name="name" defaultValue={product?.name} required maxLength={150} /></label>
    <label>Pricing<input name="pricing" defaultValue={product?.pricing} maxLength={150} /></label>
    <label>Dosage or specifications<textarea name="specifications" defaultValue={product?.specifications} maxLength={6000} /></label>
    <label>Brochure URL<input name="brochure_url" type="url" defaultValue={product?.brochure_url || ""} maxLength={2048} /></label>
    <label>{product?.has_photo ? "Replace product photo" : "Product photo"}
      <input name="photo" type="file" accept="image/jpeg,image/png,image/webp" onChange={async e => {
        const file = e.target.files[0];
        setPreview("");
        setPhotoError("");
        if (!file) return;
        if (file.size > photoLimit) {
          e.target.value = "";
          setPhotoError("Choose a photo up to 3 MB.");
          return;
        }
        try { setPreview("data:" + file.type + ";base64," + await encodePhoto(file)); }
        catch (error) { setPhotoError(error.message); }
      }} />
    </label>
    <small>JPEG, PNG or WebP · up to 3 MB</small>
    {preview && <img className="product-photo" src={preview} alt="Selected product photo preview" />}
    {photoError && <p role="alert">{photoError}</p>}
    <button className="primary" disabled={busy}>{product ? "Save changes" : "Add for review"}</button>
  </form>;
}

function ProductPhoto({ id, name }) {
  const [photo, setPhoto] = useState(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    api(`products/${id}/photo`, { signal: controller.signal })
      .then(result => setPhoto(result.image))
      .catch(() => { if (!controller.signal.aborted) setFailed(true); });
    return () => controller.abort();
  }, [id]);
  if (failed) return <p role="alert">Photo could not be loaded.</p>;
  return photo ? <img className="product-photo" src={"data:image/jpeg;base64," + photo} alt={name} /> :
    <p role="status">Loading photo...</p>;
}

export default function Products({ role }) {
  const admin = role === "admin";
  const reviewer = role === "compliance_officer";
  const [name, setName] = useState("");
  const [status, setStatus] = useState("");
  const [opened, setOpened] = useState(null);
  const [editing, setEditing] = useState(null);
  const [page, setPage] = useState(1);
  const [version, refresh] = useState(0);
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let active = true;
    setResult(null);
    const params = new URLSearchParams({ page, q: name });
    if (!admin && !reviewer) params.set("status", "approved");
    else if (status) params.set("status", status);
    api("products?" + params)
      .then(data => { if (active) setResult(data); })
      .catch(e => { if (active) setError(e.message); });
    return () => { active = false; };
  }, [page, version, name, status, admin, reviewer]);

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
      <ProductForm busy={busy} onSave={async product => {
        if (!(await save("products", product, "POST"))) return false;
        setPage(1);
        return true;
      }} />
    </details>}
    <div className="card compliance-filters">
      <label>Search by product ID or name<input type="search" value={name} maxLength={150}
        onChange={e => { setName(e.target.value); setPage(1); }} /></label>
      {(admin || reviewer) && <label>Review status<select value={status} onChange={e => { setStatus(e.target.value); setPage(1); }}>
        <option value="">All statuses</option>
        <option value="pending_review">Pending Review</option>
        <option value="approved">Approved</option>
        <option value="rejected">Rejected</option>
      </select></label>}
    </div>
    {!result && !error && <p role="status">Loading catalog…</p>}
    {result?.items.length === 0 && <p className="card">No products have been added.</p>}
    {result?.items.map(product => <details className="card compliance-panel" key={product.id} open={opened === product.id}
      onToggle={e => { if (e.currentTarget.open) setOpened(product.id); else setOpened(id => id === product.id ? null : id); }}>
      <summary><strong>#{product.id} · {product.name}</strong> · <span data-review={product.status}>{product.status.replaceAll("_", " ")}</span></summary>
      {opened === product.id && product.has_photo && <ProductPhoto id={product.id} name={product.name} />}
      <dl>
        <dt>Pricing</dt><dd>{product.pricing || "Not provided"}</dd>
        <dt>Dosage or specifications</dt><dd className="compliance-remark">{product.specifications || "Not provided"}</dd>
      </dl>
      {product.brochure_url && <a href={product.brochure_url} target="_blank" rel="noreferrer">View brochure</a>}
      {admin ? <>
        {product.remark && <p className="compliance-remark">{product.remark}</p>}
        <p><button type="button" onClick={() => setEditing(editing === product.id ? null : product.id)}>
          {editing === product.id ? "Cancel edit" : "Edit product"}
        </button></p>
        {editing === product.id && <ProductForm product={product} busy={busy} onSave={async values => {
          if (!(await save(`products/${product.id}`, values, "PUT"))) return false;
          setEditing(null);
          return true;
        }} />}
      </> : reviewer &&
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
