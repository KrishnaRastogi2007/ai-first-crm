import React, { useEffect, useRef, useState } from "react";
import { useVisitCheckIn } from "./VisitCheckIn";
import AudioPanel from "./AudioPanel";
import SentimentField from "./SentimentField";
import ProductPicker from "./ProductPicker";
import ChatPanel from "../../components/ai/ChatPanel";
import { api, write } from "../../app/api";
import { formatLabel } from "../../utils/formatLabel";

function Entries({
  title,
  values,
  change,
  samples = false,
  searchable = false,
}) {
  const [name, input] = useState(""),
    [quantity, count] = useState(1);
  const [choices, setChoices] = useState([]);
  useEffect(() => {
    let active = true;
    if (!searchable || !name.trim()) {
      setChoices([]);
      return;
    }
    const timer = setTimeout(
      () =>
        api("interactions/catalog/materials?query=" + encodeURIComponent(name))
          .then((r) => active && setChoices(r))
          .catch(() => active && setChoices([])),
      250,
    );
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [searchable, name]);
  return (
    <fieldset>
      <legend>{title}</legend>
      <label>
        {samples
          ? "Sample name"
          : searchable
            ? "Search or add material"
            : "Name"}
        <input
          data-entry=""
          list={searchable ? "known-materials" : undefined}
          value={name}
          maxLength={200}
          onKeyDown={(e) => {
            if (e.key === "Enter") e.preventDefault();
          }}
          onChange={(e) => input(e.target.value)}
        />
      </label>
      {searchable && (
        <datalist id="known-materials">
          {choices.map((c) => (
            <option key={c} value={c} />
          ))}
        </datalist>
      )}
      {samples && (
        <label>
          Quantity
          <input
            type="number"
            min="1"
            max="10000"
            value={quantity}
            onChange={(e) => count(Number(e.target.value))}
          />
        </label>
      )}
      <button
        type="button"
        disabled={
          !name.trim() ||
          values.length >= 100 ||
          (samples &&
            !(Number.isInteger(quantity) && quantity > 0 && quantity <= 10000))
        }
        onClick={() => {
          change([
            ...values,
            samples ? { name: name.trim(), quantity } : name.trim(),
          ]);
          input("");
          count(1);
        }}
      >
        {samples ? "Add sample" : "Add"}
      </button>
      {values.map((v, i) => (
        <p key={i}>
          {samples ? v.name + " × " + v.quantity : v}{" "}
          <button
            type="button"
            onClick={() => change(values.filter((_, j) => i !== j))}
          >
            Remove
          </button>
        </p>
      ))}
    </fieldset>
  );
}

export default function InteractionForm({ onSaved, onBusyChange, user, voiceOnly = false }) {
  const [query, search] = useState(""),
    [matches, list] = useState([]),
    [hcp, select] = useState(null);
  const [products, setProducts] = useState([]);
  const [subject, title] = useState(""),
    [kind, type] = useState("meeting"),
    [date, time] = useState("");
  const [notes, note] = useState(""),
    [outcomes, outcome] = useState("");
  const [attendees, people] = useState([]),
    [materials, material] = useState([]),
    [samples, sample] = useState([]),
    [sentiment, feel] = useState("");
  const [actions, tasks] = useState([]),
    [suggestions, suggest] = useState([]),
    [error, fail] = useState(""),
    [busy, loading] = useState(false);
  const key = useRef(crypto.randomUUID());
  const [voiceSelected, setVoiceSelected] = useState(false);
  const showVoice = voiceOnly || voiceSelected;
  const gps = useVisitCheckIn(showVoice ? null : kind, hcp?.id);
  const [voiceBusy, setVoiceBusy] = useState(false);
  const [searchOpen, setSearchOpen] = useState(false);
  const [searchStatus, setSearchStatus] = useState("");
  const isRep = user?.role === "field_representative";
  useEffect(() => {
    if (!searchOpen || hcp) return;
    const controller = new AbortController();
    const term = query.trim();
    const id = term.match(/^#?([0-9]+)$/)?.[1];
    setSearchStatus("Searching HCPs...");
    const timer = setTimeout(async () => {
      try {
        const params = new URLSearchParams({ limit: "15" });
        if (term) params.set("keyword", term);
        const data = await api(id ? "hcps/" + id : "hcps?" + params, { signal: controller.signal });
        if (controller.signal.aborted) return;
        const items = id ? [data] : data.items;
        list(items);
        setSearchStatus(items.length ? "" : isRep ? "No matching HCP assigned to you." : "No matching HCP.");
      } catch (e) {
        if (!controller.signal.aborted) {
          list([]);
          setSearchStatus(e.status === 404 ? "No matching HCP available." : e.message);
        }
      }
    }, 200);
    return () => { controller.abort(); clearTimeout(timer); };
  }, [query, hcp, searchOpen, isRep]);
  async function run(fn) {
    loading(true);
    onBusyChange?.(true);
    fail("");
    try {
      await fn();
    } catch (e) {
      fail(e.message);
    } finally {
      loading(false);
      onBusyChange?.(false);
    }
  }
  function addAction(notes = "") {
    tasks([...actions, { notes, due: "" }]);
  }
  function updateAction(index, field, value) {
    tasks(actions.map((a, i) => (i === index ? { ...a, [field]: value } : a)));
  }
  async function save(e) {
    e.preventDefault();
    if (!hcp || busy || voiceBusy || gps.blocked) return;
    const pending = Array.from(e.currentTarget.querySelectorAll("[data-entry]"))
      .find(field => field.value.trim());
    if (pending) {
      pending.closest("details").open = true;
      pending.focus();
      fail("Click Add to include the pending entry, or clear it before saving.");
      return;
    }
    await run(async () => {
      const created = await write(
          "interactions",
          {
            ...gps.payload,
            hcp_id: hcp.id,
            subject,
            product_ids: products.map(product => product.id),
            interaction_type: kind,
            interaction_date: date ? new Date(date).toISOString() : null,
            notes,
            details: {
              attendees,
              materials,
              samples,
              sentiment: sentiment || null,
              outcomes,
            },
            followups: actions.map((a) => ({
              notes: a.notes,
              due_date: new Date(a.due).toISOString(),
            })),
          },
          "POST",
          { "Idempotency-Key": key.current },
      );
      await onSaved({ interaction_id: created.id });
    });
  }
  return (
    <div className={showVoice ? "interaction-layout voice-only" : "interaction-layout"}>
      <section>
        {!voiceOnly && <div className="heading-actions" role="group" aria-label="Interaction entry method">
          <button type="button" aria-pressed={!showVoice} className={!showVoice ? "primary" : undefined}
            disabled={busy || voiceBusy} onClick={() => setVoiceSelected(false)}>Manual entry</button>
          <button type="button" aria-pressed={showVoice} className={showVoice ? "primary" : undefined}
            disabled={busy || voiceBusy} onClick={() => setVoiceSelected(true)}>Voice log</button>
        </div>}
        {showVoice && !hcp && <p>Select an HCP to open voice recording and confirm consent.</p>}
        <label>
          Find HCP
          <input
            value={hcp?.name ?? query}
            placeholder="Search by HCP ID, name or organization"
            maxLength={100}
            onFocus={() => setSearchOpen(true)}
            disabled={voiceBusy || busy}
            onChange={(e) => {
              search(e.target.value);
              select(null);
              list([]);
            }}
          />
        </label>
        {!hcp && searchOpen && searchStatus && <p role="status">{searchStatus}</p>}
        {!hcp &&
          matches.map((h) => (
            <button type="button" key={h.id} onClick={() => select(h)}>
              {h.name} · {h.organization || h.specializations?.map(({ name }) => name).join(", ") || h.specialty || "Not specified"} · HCP ID {h.id}
            </button>
          ))}
        {hcp && (
          <p>
            HCP ID {hcp.id} · Assigned to {hcp.assigned_to_name || (hcp.assigned_to ? "User ID " + hcp.assigned_to : "nobody")}
          </p>
        )}
        {showVoice && hcp && (
          <AudioPanel
            key={hcp.id}
            hcpId={hcp.id}
            user={user}
            onSave={onSaved}
            onBusyChange={(active) => {
              setVoiceBusy(active);
              onBusyChange?.(active);
            }}
          />
        )}
        {!showVoice && <form onSubmit={save}>
          <fieldset disabled={busy || voiceBusy}>
            <legend>Manual interaction details</legend>
            <label>
              Subject
              <input
                required
                maxLength={500}
                value={subject}
                onChange={(e) => title(e.target.value)}
              />
            </label>
            <label>
              Type
              <select value={kind} onChange={(e) => type(e.target.value)}>
                {[
                  "meeting",
                  "call",
                  "email",
                  "visit",
                  "video_call",
                  "other",
                ].map((t) => (
                  <option key={t} value={t}>{formatLabel(t)}</option>
                ))}
              </select>
            </label>
            {gps.control}
            <label>
              Date and time
              <input
                type="datetime-local"
                value={date}
                onChange={(e) => time(e.target.value)}
              />
            </label>
            <ProductPicker products={products} onChange={setProducts} disabled={busy} />
            <label>
              Discussion notes
              <textarea
                maxLength={64000}
                placeholder="What did you discuss with the HCP?"
                value={notes}
                onChange={(e) => note(e.target.value)}
              />
            </label>
            <label>
              Outcomes
              <textarea
                maxLength={12000}
                placeholder="What was decided or agreed?"
                value={outcomes}
                onChange={(e) => outcome(e.target.value)}
              />
            </label>
            <SentimentField key={hcp?.id || 0} notes={notes} outcomes={outcomes}
              value={sentiment} onChange={feel} />
            <Entries
              title="Samples distributed"
              values={samples}
              change={sample}
              samples
            />
            <details>
              <summary>Optional details - attendees and materials</summary>
              <Entries title="Attendees" values={attendees} change={people} />
              <Entries
                title="Materials shared"
                values={materials}
                change={material}
                searchable
              />
            </details>
            <h3>Follow-up actions</h3>
            <button type="button" disabled={actions.length >= 20} onClick={() => addAction()}>
              Add task
            </button>
            <button
              type="button"
              disabled={actions.length >= 20 || (!notes.trim() && !outcomes.trim())}
              onClick={() =>
                run(async () =>
                  suggest(
                    (
                      await write("interactions/followup-suggestions", {
                        notes: [notes, outcomes]
                          .join("\n")
                          .slice(0, 12000),
                      })
                    ).suggestions,
                  ),
                )
              }
            >
              Suggest from notes
            </button>
            {actions.length >= 20 && <p>Maximum 20 follow-up tasks per interaction.</p>}
            {actions.length < 20 && suggestions.map((s, i) => (
              <button
                key={i}
                type="button"
                onClick={() => {
                  addAction(s);
                  suggest(suggestions.filter((_, j) => j !== i));
                }}
              >
                Add: {s}
              </button>
            ))}
            {actions.map((a, i) => (
              <div key={i}>
                <label>
                  Task for me
                  <input
                    required
                    maxLength={2000}
                    value={a.notes}
                    onChange={(e) => updateAction(i, "notes", e.target.value)}
                  />
                </label>
                <label>
                  Due date
                  <input
                    required
                    type="datetime-local"
                    value={a.due}
                    onChange={(e) => updateAction(i, "due", e.target.value)}
                  />
                </label>
                <button
                  type="button"
                  onClick={() => tasks(actions.filter((_, j) => j !== i))}
                >
                  Remove task
                </button>
              </div>
            ))}
          </fieldset>
          <button className="primary" disabled={!hcp || busy || voiceBusy || gps.blocked}>
            Log manual interaction
          </button>
        </form>}
        {error && <p role="alert">{error}</p>}
      </section>
      {!showVoice && <section>
        <ChatPanel
          key={hcp?.id || 0}
          context={hcp ? { id: hcp.id, name: hcp.name } : null}
        />
      </section>}
    </div>
  );
}
