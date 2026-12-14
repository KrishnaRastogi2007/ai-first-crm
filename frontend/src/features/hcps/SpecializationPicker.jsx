import React, { useEffect, useId, useState } from "react";
import { Check, ChevronDown, Plus, Search, X } from "lucide-react";
import { api, write } from "../../app/api";
import "./SpecializationPicker.css";

export default function SpecializationPicker({ selected = [], legacy, admin, disabled }) {
  const [items, setItems] = useState(selected);
  const [query, setQuery] = useState("");
  const [matches, setMatches] = useState([]);
  const [status, setStatus] = useState("loading");
  const [error, setError] = useState("");
  const [adding, setAdding] = useState(false);
  const [open, setOpen] = useState(false);
  const resultsId = useId();
  const term = query.trim();

  useEffect(() => {
    const controller = new AbortController();
    const timer = setTimeout(async () => {
      try {
        const result = await api("specializations?" + new URLSearchParams({ query: term, limit: "50" }), {
          signal: controller.signal,
        });
        setMatches(result);
        setStatus("ready");
      } catch (e) {
        if (!controller.signal.aborted) {
          setError(e.message);
          setStatus("error");
        }
      }
    }, 200);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [term]);

  function search(value) {
    if (value.trim() !== term) {
      setStatus("loading");
      setMatches([]);
    }
    setError("");
    setQuery(value);
  }

  function toggle(item) {
    setItems((current) => current.some(({ id }) => id === item.id)
      ? current.filter(({ id }) => id !== item.id)
      : [...current, item]);
  }

  async function addToCatalog() {
    setAdding(true);
    setError("");
    try {
      const item = await write("specializations", { name: term });
      setItems((current) => [...current, item]);
      search("");
    } catch (e) {
      setError(e.message);
    } finally {
      setAdding(false);
    }
  }

  const exact = matches.some((item) => item.name.toLowerCase() === term.toLowerCase());

  return (
    <div className="specialization-picker">
      <input type="hidden" name="specialization_ids" value={JSON.stringify(items.map(({ id }) => id))} />
      <fieldset disabled={disabled || adding}>
        <legend>Specializations <span>Optional</span></legend>
        {legacy && <small className="specialization-legacy">Existing specialty: {legacy}</small>}
        {items.length > 0 && (
          <ul className="specialization-tags" aria-label="Selected specializations">
          {items.map(({ id, name }) => (
            <li key={id}>
              <span>{name}</span>
              <button type="button" onClick={() => toggle({ id, name })}
                aria-label={`Remove ${name}`}><X size={14} aria-hidden="true" /></button>
            </li>
          ))}
          </ul>
        )}
        <div className="specialization-search">
          <Search size={16} aria-hidden="true" />
          <input aria-label="Search specializations" aria-controls={resultsId}
            placeholder="Search or choose specializations" autoComplete="off"
            value={query} maxLength={150} onFocus={() => setOpen(true)}
            onChange={(e) => { setOpen(true); search(e.target.value); }}
            onKeyDown={(e) => {
            if (e.key === "Enter") {
              e.preventDefault();
              if (open && term && status === "ready") {
                const match = matches.find(({ name }) => name.toLowerCase() === term.toLowerCase())
                  ?? (matches.length === 1 ? matches[0] : null);
                if (match && !items.some(({ id }) => id === match.id)) {
                  toggle(match);
                  search("");
                }
              }
            }
              if (e.key === "Escape" && open) {
                e.preventDefault();
                setOpen(false);
              }
            }} />
          <button type="button" aria-expanded={open} aria-controls={resultsId}
            aria-label={open ? "Hide specialization choices" : "Show specialization choices"}
            onClick={() => setOpen(!open)}><ChevronDown size={16} aria-hidden="true" /></button>
        </div>
        {error && <small className="specialization-error" role="alert">{error}</small>}
        <div id={resultsId} hidden={!open} className="specialization-results">
          {status === "loading" && <small role="status">Searching…</small>}
          {status === "ready" && (
            <>
              <ul aria-label="Matching specializations">
                {matches.map((item) => {
                  const checked = items.some(({ id }) => id === item.id);
                  return (
                    <li key={item.id}>
                      <button type="button" aria-pressed={checked} onClick={() => toggle(item)}>
                        <span className="specialization-check" aria-hidden="true">
                          {checked && <Check size={13} />}
                        </span>
                        {item.name}
                      </button>
                    </li>
                  );
                })}
              </ul>
              {!matches.length && <small>No matching specializations.</small>}
              {term && !exact && (admin
                ? <button className="specialization-add" type="button" onClick={addToCatalog}>
                    <Plus size={16} aria-hidden="true" /> Add “{term}” to catalog
                  </button>
                : <small>Ask an admin to add a missing specialization.</small>)}
            </>
          )}
        </div>
      </fieldset>
    </div>
  );
}
