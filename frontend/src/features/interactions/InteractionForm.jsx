import React, { useEffect, useRef, useState } from "react";
import AudioPanel from "./AudioPanel";
import ChatPanel from "../../components/ai/ChatPanel";
import { api, write } from "../../app/api";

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
          list={searchable ? "known-materials" : undefined}
          value={name}
          maxLength={200}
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
        Add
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

export default function InteractionForm({ onSaved, onBusyChange }) {
  const [query, search] = useState(""),
    [matches, list] = useState([]),
    [hcp, select] = useState(null);
  const [subject, title] = useState(""),
    [kind, type] = useState("meeting"),
    [date, time] = useState("");
  const [notes, note] = useState(""),
    [transcript, transcribe] = useState(""),
    [topics, discuss] = useState(""),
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
  const savedId = useRef(null);
  const [voiceFile, setVoiceFile] = useState(null);
  useEffect(() => {
    let active = true;
    const timer = setTimeout(
      () =>
        api("hcps?limit=15&keyword=" + encodeURIComponent(query.trim()))
          .then((r) => active && list(r.items))
          .catch((e) => active && fail(e.message)),
      250,
    );
    if (!query.trim()) {
      clearTimeout(timer);
      list([]);
    }
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [query]);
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
    if (!hcp || busy) return;
    await run(async () => {
      if (savedId.current === null) {
        const created = await write(
          "interactions",
          {
            hcp_id: hcp.id,
            subject,
            interaction_type: kind,
            interaction_date: date ? new Date(date).toISOString() : null,
            notes,
            details: {
              attendees,
              materials,
              samples,
              sentiment: sentiment || null,
              topics,
              outcomes,
              transcript,
              voice_consent: Boolean(transcript),
            },
            followups: actions.map((a) => ({
              notes: a.notes,
              due_date: new Date(a.due).toISOString(),
            })),
          },
          "POST",
          { "Idempotency-Key": key.current },
        );
        savedId.current = created.id;
      }
      if (voiceFile) {
        const body = new FormData();
        body.append("file", voiceFile);
        try {
          await api("interactions/" + savedId.current + "/audio", {
            method: "PUT",
            body,
          });
        } catch (error) {
          throw new Error(
            "Interaction saved. Audio attachment failed: " + error.message,
          );
        }
      }
      onSaved();
    });
  }
  return (
    <div className="interaction-layout">
      <section>
        <label>
          Find HCP
          <input
            value={query}
            placeholder="Search by name or organization"
            disabled={!!transcript}
            onChange={(e) => {
              search(e.target.value);
              select(null);
            }}
          />
        </label>
        {!hcp &&
          matches.map((h) => (
            <button key={h.id} onClick={() => select(h)}>
              {h.name} · {h.organization || h.specialty} · #{h.id}
            </button>
          ))}
        {hcp && (
          <p>
            Selected HCP: {hcp.name} (#{hcp.id})
          </p>
        )}
        {savedId.current === null && (
          <AudioPanel
            key={hcp?.id || 0}
            hcpId={hcp?.id}
            onPreview={(p, file) => {
              transcribe(p.transcript);
              note(p.summary);
              setVoiceFile(file);
              title((current) => current || "Voice interaction");
            }}
          />
        )}
        <form onSubmit={save}>
          <fieldset disabled={busy || savedId.current !== null}>
            <legend>Interaction details</legend>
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
                  <option key={t}>{t}</option>
                ))}
              </select>
            </label>
            <label>
              Date and time
              <input
                type="datetime-local"
                value={date}
                onChange={(e) => time(e.target.value)}
              />
            </label>
            {transcript && (
              <details>
                <summary>Original transcript</summary>
                <p>{transcript}</p>
              </details>
            )}
            <label>
              Summary / notes
              <textarea value={notes} onChange={(e) => note(e.target.value)} />
            </label>
            <label>
              Topics discussed
              <textarea
                maxLength={12000}
                value={topics}
                onChange={(e) => discuss(e.target.value)}
              />
            </label>
            <Entries title="Attendees" values={attendees} change={people} />
            <Entries
              title="Materials shared"
              values={materials}
              change={material}
              searchable
            />
            <Entries
              title="Samples distributed"
              values={samples}
              change={sample}
              samples
            />
            <label>
              Observed sentiment
              <select value={sentiment} onChange={(e) => feel(e.target.value)}>
                <option value="">Unspecified</option>
                {["positive", "neutral", "negative"].map((v) => (
                  <option key={v}>{v}</option>
                ))}
              </select>
            </label>
            <label>
              Outcomes
              <textarea
                maxLength={12000}
                value={outcomes}
                onChange={(e) => outcome(e.target.value)}
              />
            </label>
            <h3>Follow-up actions</h3>
            <button type="button" onClick={() => addAction()}>
              Add task
            </button>
            <button
              type="button"
              disabled={!notes && !topics && !outcomes}
              onClick={() =>
                run(async () =>
                  suggest(
                    (
                      await write("interactions/followup-suggestions", {
                        notes: [notes, topics, outcomes]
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
            {suggestions.map((s, i) => (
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
          <button className="primary" disabled={!hcp || busy}>
            {savedId.current === null
              ? "Confirm and log interaction"
              : "Retry audio attachment"}
          </button>
        </form>
        {error && <p role="alert">{error}</p>}
      </section>
      <section>
        <ChatPanel
          key={hcp?.id || 0}
          context={hcp ? { id: hcp.id, name: hcp.name } : null}
        />
      </section>
    </div>
  );
}
