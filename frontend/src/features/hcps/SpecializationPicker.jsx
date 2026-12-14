import React, { useEffect, useState } from "react";
import { api, write } from "../../app/api";

export default function SpecializationPicker({ selected = [], legacy, admin, disabled }) {
  const [items, setItems] = useState(selected);
  const [query, setQuery] = useState("");
  const [matches, setMatches] = useState([]);
  const [status, setStatus] = useState("loading");
  const [error, setError] = useState("");
  const [adding, setAdding] = useState(false);
  const [open, setOpen] = useState(false);
  const term = query.trim();

  useEffect(() => {
    const controller = new AbortController();
    const timer = setTimeout(async () => {
      try {
        const result = await api("specializations?" + new URLSearchParams({ query: term }), {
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

  function choose(item) {
    setItems((current) => current.some(({ id }) => id === item.id) ? current : [...current, item]);
    search("");
    setOpen(false);
  }

  async function addToCatalog() {
    setAdding(true);
    setError("");
    try {
      choose(await write("specializations", { name: term }));
    } catch (e) {
      setError(e.message);
    } finally {
      setAdding(false);
    }
  }

  const exact = matches.some((item) => item.name.toLowerCase() === term.toLowerCase());
  const choices = matches.filter((item) => !items.some(({ id }) => id === item.id));

  return (
    <fieldset disabled={disabled || adding}>
      <legend>Specializations</legend>
      <input type="hidden" name="specialization_ids" value={JSON.stringify(items.map(({ id }) => id))} />
      {legacy && <small>Existing specialty: {legacy}</small>}
      {items.length > 0 && (
        <ul aria-label="Selected specializations">
          {items.map(({ id, name }) => (
            <li key={id}>
              {name}{" "}
              <button type="button" onClick={() => setItems(items.filter((item) => item.id !== id))}
                aria-label={`Remove ${name}`}>Remove</button>
            </li>
          ))}
        </ul>
      )}
      <label>
        Search specializations
        <input value={query} maxLength={150} onFocus={() => setOpen(true)}
          onChange={(e) => { setOpen(true); search(e.target.value); }}
          onKeyDown={(e) => {
            if (e.key === "Enter") e.preventDefault();
            if (e.key === "Escape" && open) {
              e.preventDefault();
              setOpen(false);
            }
          }} />
      </label>
      {error && <small role="alert">{error}</small>}
      {open && status === "loading" && <small role="status">Searching…</small>}
      {open && status === "ready" && (
        <div>
          {choices.map((item) => (
            <button type="button" key={item.id} onClick={() => choose(item)}>{item.name}</button>
          ))}
          {!choices.length && <small>No unselected matches.</small>}
          {term && !exact && (admin
            ? <button type="button" onClick={addToCatalog}>Add “{term}” to catalog</button>
            : <small>Ask an admin to add a missing specialization.</small>)}
        </div>
      )}
    </fieldset>
  );
}
