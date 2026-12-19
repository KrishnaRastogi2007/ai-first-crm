import React, { useEffect, useState } from "react";
import { api, write } from "../../app/api";
import useProducts from "./useProducts";
import "./compliance.css";

function ProductReview({ product, onSave, busy }) {
  const [remark, setRemark] = useState(product.remark);
  return <form onSubmit={e => {
    e.preventDefault();
    const status = e.nativeEvent.submitter?.value;
    if (status && !busy) onSave(status, remark.trim());
  }}>
    <label>Compliance remark (required to reject)<textarea value={remark} onChange={e => setRemark(e.target.value)} maxLength={4000} /></label>
    <div className="compliance-filters">
      <button className="primary" disabled={busy} value="approved">Approve</button>
      <button disabled={busy || !remark.trim()} value="rejected">Reject</button>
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
  const [encoding, setEncoding] = useState(false);
  const [removePhoto, setRemovePhoto] = useState(false);
  const [preview, setPreview] = useState("");
  const [photoError, setPhotoError] = useState("");

  const [selectedFile, setSelectedFile] = useState(null);
  useEffect(() => {
    if (!selectedFile) return;
    let active = true;
    encodePhoto(selectedFile)
      .then(data => { if (active) setPreview("data:" + selectedFile.type + ";base64," + data); })
      .catch(e => { if (active) setPhotoError(e.message); });
    return () => { active = false; };
  }, [selectedFile]);

  async function submit(event) {
    event.preventDefault();
    if (busy || encoding || photoError) return;
    const form = event.currentTarget;
    const { photo, ...values } = Object.fromEntries(new FormData(form));
    setPhotoError("");
    if (!values.name.trim()) {
      setPhotoError("Enter a product name.");
      return;
    }
    setEncoding(true);
    if (product) {
      values.version = product.version;
      values.remove_photo = removePhoto;
    }
    try {
      if (photo?.size) values.photo = preview ? preview.split(",")[1] : await encodePhoto(photo);
      values.brochure_url ||= null;
      if (await onSave(values)) {
        form.reset();
        setSelectedFile(null);
        setPreview("");
      }
    } catch (e) {
      setPhotoError(e.message);
    } finally {
      setEncoding(false);
    }
  }

  return <form onSubmit={submit}>
    <fieldset className="product-fields" disabled={busy || encoding}>
    <label>Product name<input name="name" onChange={() => setPhotoError("")} defaultValue={product?.name} required maxLength={150} /></label>
    <label>Pricing<input name="pricing" defaultValue={product?.pricing} maxLength={150} /></label>
    <label>Dosage or specifications<textarea name="specifications" defaultValue={product?.specifications} maxLength={6000} /></label>
    <label>Brochure URL (HTTPS)<input pattern="https://.+" name="brochure_url" type="url" defaultValue={product?.brochure_url || ""} maxLength={2048} /></label>
    <label>{product?.has_photo ? "Replace product photo" : "Product photo"}
      <input name="photo" type="file" disabled={removePhoto} accept="image/jpeg,image/png,image/webp" onChange={e => {
        const file = e.target.files[0];
        setPhotoError("");
        setPreview("");
        setSelectedFile(null);
        if (!file) return;
        if (!file.size || file.size > photoLimit || !["image/jpeg", "image/png", "image/webp"].includes(file.type)) {
          e.target.value = "";
          setPhotoError("Choose a JPEG, PNG or WebP photo up to 3 MB.");
          return;
        }
        setSelectedFile(file);
      }} />
    </label>
    {product?.has_photo && <label className="photo-remove">
      <input type="checkbox" checked={removePhoto} disabled={!!preview}
        onChange={e => setRemovePhoto(e.target.checked)} /> Remove existing photo
    </label>}
    <small>JPEG, PNG or WebP · up to 3 MB</small>
    {preview && <img className="product-photo" src={preview} alt="Selected product photo preview" />}
    {photoError && <p role="alert">{photoError} <button type="button" onClick={() => setPhotoError("")}>Dismiss</button></p>}
    {product && <small>Changes return this product to pending review and hide it from new interactions until approved.</small>}
    <button className="primary" disabled={busy}>{product ? "Save changes" : "Add for review"}</button>
    </fieldset>
  </form>;
}

function ProductPhoto({ id, name, version }) {
  const [photo, setPhoto] = useState(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    api(`products/${id}/photo?version=${version}`, { signal: controller.signal })
      .then(result => setPhoto(result.image))
      .catch(() => { if (!controller.signal.aborted) setFailed(true); });
    return () => controller.abort();
  }, [id, version]);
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
  const { result, error: loadError, reload } = useProducts(name, admin || reviewer ? status : "approved", page);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (page > 1 && result?.items.length === 0) setPage(page - 1);
  }, [page, result]);

  function resetView() {
    setOpened(null);
    setEditing(null);
    setError("");
    setNotice("");
  }

  async function save(path, values, method) {
    setBusy(true);
    setNotice("");
    setError("");
    try {
      const saved = await write(path, values, method);
      const id = saved.id ?? path.split("/")[1];
      setNotice("Product ID " + id + " saved. Status: " + saved.status.replaceAll("_", " ") + ".");
      reload();
      return true;
    } catch (e) {
      setError(e.message);
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function remove(product) {
    if (busy || !window.confirm(`Remove Product ID ${product.id} · ${product.name} from the catalog? Existing interactions will retain their product history.`)) return;
    setBusy(true);
    setNotice("");
    setError("");
    try {
      await api(`products/${product.id}?version=${product.version}`, { method: "DELETE" });
      setEditing(null);
      setOpened(null);
      setNotice(`Product ID ${product.id} removed from the catalog.`);
      reload();
    } catch (error) {
      setError(error.message);
    } finally {
      setBusy(false);
    }
  }

  return <div className="compliance-page">
    <h1>Products</h1>
    {notice && <p className="card" role="status">{notice}</p>}
    {(error || loadError) && <p role="alert">{error || loadError} <button disabled={busy}
      onClick={() => { resetView(); reload(); }}>Refresh catalog</button></p>}
    {admin && <details className="card compliance-panel">
      <summary>Add product</summary>
      <ProductForm busy={busy} onSave={async product => {
        if (!(await save("products", product, "POST"))) return false;
        setPage(1);
        setStatus("");
        setName("");
        setEditing(null);
        setOpened(null);
        return true;
      }} />
    </details>}
    <div className="card compliance-filters">
      <label>Search by product ID or name<input type="search" disabled={busy} value={name} maxLength={150}
        onChange={e => { resetView(); setName(e.target.value); setPage(1); }} /></label>
      {(admin || reviewer) && <label>Review status<select disabled={busy} value={status} onChange={e => { resetView(); setStatus(e.target.value); setPage(1); }}>
        <option value="">All statuses</option>
        <option value="pending_review">Pending Review</option>
        <option value="approved">Approved</option>
        <option value="rejected">Rejected</option>
      </select></label>}
    </div>
    {!result && !loadError && <p role="status">Loading catalog…</p>}
    {result?.items.length === 0 && <p className="card">{name || status ? "No products match these filters." : "No products available."}</p>}
    {result?.items.map(product => <details className="card compliance-panel" key={product.id} open={opened === product.id}
      onToggle={e => { if (e.currentTarget.open) setOpened(product.id); else setOpened(id => id === product.id ? null : id); }}>
      <summary className="product-summary"><strong>Product ID {product.id} · {product.name}</strong> · <span data-review={product.status}>{product.status.replaceAll("_", " ")}</span></summary>
      {opened === product.id && product.has_photo && <ProductPhoto key={product.version} version={product.version} id={product.id} name={product.name} />}
      <dl>
        <dt>Pricing</dt><dd>{product.pricing || "Not provided"}</dd>
        <dt>Dosage or specifications</dt><dd className="compliance-remark">{product.specifications || "Not provided"}</dd>
      </dl>
      {product.brochure_url && <a href={product.brochure_url} target="_blank" rel="noreferrer">View brochure</a>}
      {admin ? <>
        {product.remark && <p className="compliance-remark"><strong>Compliance remark </strong>{product.remark}</p>}
        <div className="product-admin-actions"><button type="button" disabled={busy} onClick={() => setEditing(editing === product.id ? null : product.id)}>
          {editing === product.id ? "Cancel edit" : "Edit product"}
        </button><button type="button" className="product-remove-action" disabled={busy} onClick={() => remove(product)}>Remove product</button></div>
        {editing === product.id && <ProductForm product={product} busy={busy} onSave={async values => {
          if (!(await save(`products/${product.id}`, values, "PUT"))) return false;
          setEditing(null);
          return true;
        }} />}
      </> : reviewer &&
       <ProductReview product={product} busy={busy}
         onSave={(status, remark) => save(`products/${product.id}/compliance`, { status, remark, version: product.version }, "PUT")} />}
    </details>)}
    {result && <div className="compliance-filters">
      <button disabled={busy || page === 1} onClick={() => { resetView(); setPage(page - 1); }}>Previous</button>
      <span>Page {page}</span>
      <button disabled={busy || !result.has_more} onClick={() => { resetView(); setPage(page + 1); }}>Next</button>
    </div>}
  </div>;
}
