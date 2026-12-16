import React, { useId, useState } from "react";
import useProducts from "../compliance/useProducts";
import "./ProductPicker.css";

export default function ProductPicker({ products, onChange, initial = [], disabled, onPickSample }) {
  const id = useId();
  const [saved, setSaved] = useState(initial);
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(1);
  const { result, error, reload } = useProducts(query, "approved", page);
  const selection = products ?? saved;
  const update = onChange ?? setSaved;

  return (
    <fieldset className="product-picker" disabled={disabled}>
      <legend>{onPickSample ? "Choose sample product" : "Products discussed"}</legend>
      <label htmlFor={id}>Search approved products by ID or name</label>
      <input id={id} type="search" value={query} maxLength={150} placeholder="Product ID or name"
        onChange={e => { setQuery(e.target.value); setPage(1); }}
        onKeyDown={e => { if (e.key === "Enter") e.preventDefault(); }} />
      {!onPickSample && <small aria-live="polite">{selection.length} of 20 selected{selection.length === 20 && " - remove a product to add another"}</small>}
      {error && <p role="alert">{error} <button type="button" onClick={reload}>Retry</button></p>}
      {!result && !error && <p role="status">Loading products...</p>}
      {result?.items.length === 0 && <p>No approved products found.</p>}
      {result?.items.length > 0 && (
        <ul className="product-options">
          {result.items.map(product => {
            const selected = selection.some(item => item.id === product.id);
            return <li key={product.id}>
              <button type="button" aria-pressed={selected} disabled={selected || selection.length >= 20}
                onClick={() => {
                  if (onPickSample) onPickSample(product);
                  else update([...selection, { id: product.id, name: product.name }]);
                }}>
                {selected ? "Added" : "Add"} {product.name} · Product ID {product.id}
                {product.specifications && <small>{product.specifications.slice(0, 90)}{product.specifications.length > 90 && "..."}</small>}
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
            Remove {product.name} · Product ID {product.id}
          </button>
        </li>)}
      </ul>}
      {!onPickSample && products === undefined && <input type="hidden" name="product_ids"
        value={JSON.stringify(selection.map(product => product.id))} />}
    </fieldset>
  );
}
