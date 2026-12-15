import React, { useEffect, useId, useState } from "react";
import { api } from "../../app/api";
import "./ProductPicker.css";

export default function ProductPicker({ products, onChange, initial = [], disabled }) {
  const id = useId();
  const [saved, setSaved] = useState(initial);
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(1);
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");
  const selection = products ?? saved;
  const update = onChange ?? setSaved;

  useEffect(() => {
    const controller = new AbortController();
    setResult(null);
    setError("");
    const timer = setTimeout(async () => {
      try {
        const params = new URLSearchParams({ status: "approved", q: query, page });
        const data = await api("products?" + params, { signal: controller.signal });
        if (!controller.signal.aborted) setResult(data);
      } catch (e) {
        if (!controller.signal.aborted) setError(e.message);
      }
    }, 220);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [query, page]);

  return (
    <fieldset className="product-picker" disabled={disabled}>
      <legend>Products discussed</legend>
      <label htmlFor={id}>Search approved products by ID or name</label>
      <input id={id} type="search" value={query} maxLength={150} placeholder="Product ID or name"
        onChange={e => { setQuery(e.target.value); setPage(1); }} />
      {error && <p role="alert">{error}</p>}
      {!result && !error && <p role="status">Loading products...</p>}
      {result?.items.length === 0 && <p>No approved products found.</p>}
      {result?.items.length > 0 && (
        <ul className="product-options">
          {result.items.map(product => {
            const selected = selection.some(item => item.id === product.id);
            return <li key={product.id}>
              <button type="button" aria-pressed={selected} disabled={selected || selection.length >= 20}
                onClick={() => update([...selection, { id: product.id, name: product.name }])}>
                {selected ? "Added" : "Add"} {product.name} · #{product.id}
              </button>
            </li>;
          })}
        </ul>
      )}
      {(page > 1 || result?.has_more) && <div className="product-options">
        <button type="button" disabled={page === 1 || !result} onClick={() => setPage(page - 1)}>Previous</button>
        <button type="button" disabled={!result?.has_more} onClick={() => setPage(page + 1)}>Next</button>
      </div>}
      {selection.length > 0 && <ul className="product-options" aria-label="Selected products">
        {selection.map(product => <li key={product.id}>
          <button type="button" onClick={() => update(selection.filter(item => item.id !== product.id))}>
            Remove {product.name} · #{product.id}
          </button>
        </li>)}
      </ul>}
      {products === undefined && <input type="hidden" name="product_ids"
        value={JSON.stringify(selection.map(product => product.id))} />}
    </fieldset>
  );
}
