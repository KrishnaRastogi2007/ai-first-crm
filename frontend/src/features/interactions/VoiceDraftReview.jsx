import { useVisitCheckIn } from "./VisitCheckIn";
import ProductPicker from "./ProductPicker";
import React, { useState } from "react";
import { formatLabel } from "../../utils/formatLabel";

const types = ["meeting", "call", "email", "visit", "video_call", "other"];
const statuses = ["pending", "in_progress", "completed", "cancelled"];
const factKinds = [
  "discussion", "product", "product_discussion", "product_feedback",
  "product_concern", "product_question", "product_interest", "objection",
  "positive_feedback", "open_question", "representative_commitment", "hcp_commitment", "outcome",
];
const labels = {
  subject: "Subject", interaction_type: "Interaction type", interaction_date: "Meeting date and time",
  notes: "Notes", meeting_summary: "Meeting summary", attendees: "Attendees", materials: "Materials",
  samples: "Samples distributed", sentiment: "HCP sentiment", topics: "Topics discussed",
  outcomes: "Outcomes", voice_facts: "Structured meeting facts",
};
const requiredFields = ["subject", "interaction_type", "interaction_date"];
const detailFields = ["attendees", "materials", "samples", "sentiment", "topics", "outcomes", "voice_facts"];
const localTime = (value) => {
  if (!value) return "";
  const date = new Date(value);
  return new Date(date.getTime() - date.getTimezoneOffset() * 60_000).toISOString().slice(0, 16);
};
const pretty = (value) => {
  if (Array.isArray(value)) return value.map((item) => typeof item === "string" ? item :
    item.name ? item.name + (item.quantity == null ? " (quantity unspecified)" : " × " + item.quantity) :
      formatLabel(item.kind) + " · " + item.text).join("\n") || "—";
  return value ?? "—";
};
const quotes = (items = []) => items.map(({ quote }) => quote).join("\n");
const keyOf = (value) => value.trim().toLowerCase().replace(/\s+/g, " ");
const appendUnique = (old, incoming, key) => {
  const known = new Set(old.map(key));
  return [...old, ...incoming.filter((item) => {
    const id = key(item);
    if (known.has(id)) return false;
    known.add(id);
    return true;
  })];
};
const appendText = (old, next) => old?.trim() && !old.includes(next) ? old + "\n" + next : old || next;
const distinctTopics = (proposal) => {
  const summaryQuotes = new Set(proposal.summary.map(({ quote }) => keyOf(quote)));
  return proposal.topics.filter(({ quote }) => !summaryQuotes.has(keyOf(quote)));
};

function proposedMeetingTime(draft) {
  const base = localTime(draft.baseline.interaction?.interaction_date || draft.consented_at);
  const [day, time] = base.split("T");
  const evidence = draft.proposal.meeting_date;
  return `${evidence?.date || day}T${evidence?.local_time || time}`;
}

function initialValues(draft) {
  const before = draft.baseline.interaction;
  const details = before?.details || {};
  const p = draft.proposal;
  const proposedType = types.find((type) => type === keyOf(p.interaction_type?.quote || ""));
  const values = {
    subject: p.subject?.value || before?.subject || "",
    interaction_type: proposedType || before?.interaction_type || "meeting",
    interaction_date: proposedMeetingTime(draft),
    notes: appendText(before?.notes, quotes(distinctTopics(p))),
    meeting_summary: appendText(before?.meeting_summary, quotes(p.summary)),
    topics: appendText(details.topics, quotes(p.topics)),
    outcomes: appendText(details.outcomes, quotes(p.outcomes)),
    attendees: appendUnique(details.attendees || [], p.attendees.map((v) => v.value), keyOf),
    materials: appendUnique(details.materials || [], p.materials.map((v) => v.value), keyOf),
    samples: appendUnique(details.samples || [], p.samples.map(({ name, quantity }) => ({ name, quantity })), (v) => keyOf(v.name)),
    sentiment: p.sentiment?.value || details.sentiment || "",
    voice_facts: appendUnique(details.voice_facts || [], p.facts.map(({ kind, text }) => ({ kind, text })), (fact) => fact.kind + keyOf(fact.text)),
  };
  for (const field of detailFields) {
    if (Object.hasOwn(draft.review?.interaction?.details || {}, field))
      values[field] = draft.review.interaction.details[field] ?? "";
  }
  for (const field of Object.keys(labels).filter((item) => !detailFields.includes(item))) {
    if (Object.hasOwn(draft.review?.interaction || {}, field))
      values[field] = field === "interaction_date" ? localTime(draft.review.interaction[field]) :
        draft.review.interaction[field] ?? "";
  }
  return values;
}

function CollectionEditor({ field, values, change }) {
  const sample = field === "samples";
  const update = (index, patch) => change(values.map((value, i) => i === index ? { ...value, ...patch } : value));
  return (
    <div>
      {values.map((value, i) => (
        <div className="voice-item" key={i}>
          {!sample && (
            <select aria-label="Fact category" value={value.kind}
              onChange={(e) => update(i, { kind: e.target.value })}>
              {factKinds.map((kind) => <option key={kind} value={kind}>{formatLabel(kind)}</option>)}
            </select>
          )}
          <input required maxLength={sample ? 200 : 500} aria-label={sample ? "Sample name" : "Fact"}
            value={sample ? value.name : value.text}
            onChange={(e) => update(i, sample ? { name: e.target.value } : { text: e.target.value })} />
          {sample && <input type="number" min="1" max="10000" aria-label="Quantity (optional)"
            placeholder="Quantity unknown" value={value.quantity ?? ""}
            onChange={(e) => update(i, { quantity: e.target.value ? Number(e.target.value) : null })} />}
          <button type="button" onClick={() => change(values.filter((_, index) => index !== i))}>Remove</button>
        </div>
      ))}
      <button type="button" disabled={values.length >= (sample ? 100 : 40)}
        onClick={() => change([...values, sample ? { name: "", quantity: null } : { kind: "discussion", text: "" }])}>
        {sample ? "Add sample" : "Add fact"}
      </button>
    </div>
  );
}

function InteractionField({ field, value, change, current, evidence, include, toggle, existing }) {
  const [catalogOpen, setCatalogOpen] = useState(false);
  const title = labels[field];
  const options = field === "interaction_type" ? types : field === "sentiment" ? ["", "positive", "neutral", "negative", "mixed"] : null;
  return (
    <fieldset className="voice-field">
      <legend>{title}</legend>
      {existing && <p className="voice-text"><strong>Current</strong> {pretty(current)}</p>}
      <label className="voice-check">
        <input type="checkbox" checked={include} onChange={(e) => toggle(e.target.checked)}
          disabled={!existing && requiredFields.includes(field)} />
        {existing ? "Apply this field" : "Include in interaction"}
      </label>
      {evidence && <p className="voice-text"><strong>Transcript evidence</strong> {evidence}</p>}
      {field === "interaction_date" && include && (
        <p>Time zone: {Intl.DateTimeFormat().resolvedOptions().timeZone}. {existing
          ? "Confirm the proposed date and time before applying."
          : "Check the date and time. Any part missing from the transcript defaults to the recording session time."}</p>
      )}
      {field === "sentiment" && evidence && <p>Check the suggested HCP sentiment against the quote. Change it or leave it unspecified before approving.</p>}
      {field === "sentiment" && !existing && !evidence && (
        <p>No clear HCP sentiment was found in the recording. Select a value if you can confirm it.</p>
      )}
      {field === "samples" && <details onToggle={(e) => setCatalogOpen(e.currentTarget.open)}>
        <summary>Select sample product from catalog</summary>
        {catalogOpen && <ProductPicker disabled={value.length >= 100} onPickSample={(product) => {
          toggle(true);
          change([...value, { name: product.name, quantity: null }]);
        }} />}
      </details>}
      {field === "samples" && !include && <button type="button" disabled={value.length >= 100}
        onClick={() => {
          toggle(true);
          change([...value, { name: "", quantity: null }]);
        }}>Add sample</button>}
      {include && (["samples", "voice_facts"].includes(field) ?
        <CollectionEditor field={field} values={value} change={change} /> :
        options ? <select aria-label={title} value={value} onChange={(e) => change(e.target.value)}>
          {options.map((option) => <option key={option} value={option}>{formatLabel(option) || "Unspecified"}</option>)}
        </select> :
        ["subject", "interaction_date"].includes(field) ?
          <input required aria-label={title} type={field === "subject" ? "text" : "datetime-local"}
            maxLength={500} value={value} onChange={(e) => change(e.target.value)} /> :
          <textarea aria-label={title} maxLength={field === "notes" ? 64000 : 12000}
            value={Array.isArray(value) ? value.join("\n") : value} onChange={(e) => change(e.target.value)} />
      )}
      {!include && evidence && <p className="voice-text"><strong>Proposed</strong> {pretty(value)}</p>}
    </fieldset>
  );
}

function FollowUpEditor({ entry, change, remove, tasks, user }) {
  const old = tasks.find((task) => task.id === entry.id);
  const suggestion = entry.suggestion;
  return (
    <fieldset className="voice-field">
      <legend>{suggestion ? entry.recommendation ? "AI-suggested follow-up" : "Extracted commitment" : "Follow-up"}</legend>
      {suggestion && <>
        <p>{suggestion.notes}</p>
        <blockquote>{suggestion.quote}</blockquote>
        <p>Deadline mentioned: {suggestion.date_as_spoken || "Unknown"}. Responsible: {formatLabel(suggestion.responsible || "Unresolved")}.
          {suggestion.status && " Status mentioned: " + formatLabel(suggestion.status) + "."}</p>
        {suggestion.possible_task_ids?.length > 0 &&
          <p>Possible existing match: {suggestion.possible_task_ids.map((id) => "#" + id).join(", ")}.</p>}
      </>}
      <label>
        Action for this follow-up
        <select value={entry.mode} onChange={(e) => {
          const mode = e.target.value;
          change({ ...entry, mode, id: null, fields: {
            notes: suggestion?.notes ?? entry.fields.notes ?? "",
            ...(mode === "new" ? { assigned_to: String(user.id), due_date: "", status: "pending" } : {}),
          } });
        }}>
          <option value="skip">Skip</option>
          <option value="new">Create task</option>
          {tasks.length > 0 && <option value="update">Update existing task</option>}
        </select>
      </label>
      {entry.mode === "update" && <label>
        Existing task
        <select required value={entry.id || ""} onChange={(e) => change({ ...entry, id: Number(e.target.value) || null })}>
          <option value="">Select follow-up</option>
          {tasks.map((task) => <option key={task.id} value={task.id}>#{task.id} · {task.notes?.slice(0, 75) || formatLabel(task.status)}</option>)}
        </select>
      </label>}
      {old && <p className="voice-text"><strong>Current</strong> {old.notes || "No notes"} · {formatLabel(old.status)}
        {" · Due " + new Date(old.due_date).toLocaleString() + " · User #" + old.assigned_to}</p>}
      {entry.mode !== "skip" && (entry.mode !== "update" || old) &&
        ["notes", "due_date", "assigned_to", "status"].map((field) => {
          if (field === "assigned_to" && user.role === "field_representative" && old) return null;
          const included = Object.hasOwn(entry.fields, field);
          const setField = (value) => change({ ...entry, fields: { ...entry.fields, [field]: value } });
          const title = { notes: "Task notes", due_date: "Due date and time", assigned_to: "Assignee user ID", status: "Status" }[field];
          return (
            <div key={field}>
              {old && <label className="voice-check">
                <input type="checkbox" checked={included} onChange={(e) => {
                  if (e.target.checked) {
                    setField(field === "due_date" ? localTime(old.due_date) :
                      field === "status" ? suggestion?.status || old.status : old[field] || "");
                  } else {
                    const fields = { ...entry.fields };
                    delete fields[field];
                    change({ ...entry, fields });
                  }
                }} />Change {title.toLowerCase()}
              </label>}
              {included && <label>
                {title}
                {field === "status" ? <select value={entry.fields[field]} onChange={(e) => setField(e.target.value)}>
                  {statuses.map((value) => <option key={value} value={value}>{formatLabel(value)}</option>)}
                </select> : <input required type={field === "due_date" ? "datetime-local" : field === "assigned_to" ? "number" : "text"}
                  min={field === "assigned_to" ? "1" : undefined} maxLength={12000} value={entry.fields[field]}
                  readOnly={field === "assigned_to" && user.role === "field_representative"}
                  onChange={(e) => setField(e.target.value)} />}
              </label>}
            </div>
          );
        })}
      {!suggestion && <button type="button" onClick={remove}>Remove task</button>}
    </fieldset>
  );
}

export default function VoiceDraftReview({ draft, user, busy, onReview, onApprove }) {
  const old = draft.baseline.interaction;
  const tasks = draft.baseline.followups;
  const proposal = draft.proposal;
  const [values, setValues] = useState(() => initialValues(draft));
  const [selection, setSelection] = useState(() => draft.review ?
    new Set([...Object.keys(draft.review.interaction).filter((v) => v !== "details"),
      ...Object.keys(draft.review.interaction.details || {})]) : new Set(old ? [] :
      Object.keys(labels).filter((field) => requiredFields.includes(field) ||
        (Array.isArray(values[field]) ? values[field].length : values[field]))));
  const [entries, setEntries] = useState(() => [
    ...proposal.commitments.map((suggestion) => ({ suggestion, mode: "skip", fields: {} })),
    ...(proposal.followup_recommendations || []).map((suggestion) => ({
      suggestion, recommendation: true, mode: "skip", fields: {},
    })),
    ...(draft.review?.followups || []).map(({ id, ...fields }) => ({
      id, mode: id ? "update" : "new", fields: {
        ...fields, ...(fields.due_date ? { due_date: localTime(fields.due_date) } : {}),
      },
    })),
  ]);
  const gps = useVisitCheckIn(
    old?.interaction_type !== "visit" ? draft.review?.interaction?.interaction_type : null,
    draft.id,
  );
  const [dirty, setDirty] = useState(!draft.review);
  const [error, setError] = useState("");
  const evidence = {
    subject: proposal.subject?.quote, interaction_type: proposal.interaction_type?.quote,
    interaction_date: proposal.meeting_date?.quote, meeting_summary: quotes(proposal.summary),
    notes: quotes(distinctTopics(proposal)),
    attendees: quotes(proposal.attendees), materials: quotes(proposal.materials),
    samples: proposal.samples.map((sample) =>
      pretty([sample]) + '\n“' + sample.quote + '”').join("\n"),
    sentiment: proposal.sentiment?.quote,
    topics: quotes(proposal.topics), outcomes: quotes(proposal.outcomes), voice_facts: quotes(proposal.facts),
  };
  function save(event) {
    event.preventDefault();
    setError("");
    const interaction = {};
    for (const field of selection) {
      const rawValue = values[field];
      const value = field === "interaction_date" ? new Date(rawValue).toISOString() :
        field === "sentiment" || field === "meeting_summary" || field === "notes" ? rawValue || null :
          ["attendees", "materials"].includes(field) && typeof rawValue === "string" ?
            rawValue.split("\n").map((v) => v.trim()).filter(Boolean) : rawValue;
      if (detailFields.includes(field)) {
        interaction.details ??= {};
        interaction.details[field] = value;
      } else interaction[field] = value;
    }
    if ("notes" in interaction || "meeting_summary" in interaction) {
      const notes = keyOf((Object.hasOwn(interaction, "notes") ? interaction.notes : old?.notes) || "");
      const summary = keyOf((Object.hasOwn(interaction, "meeting_summary") ? interaction.meeting_summary : old?.meeting_summary) || "");
      if (notes && notes === summary) {
        setError("Notes and meeting summary are the same. Keep only the summary or enter distinct notes.");
        return;
      }
    }
    const selected = entries.filter((entry) => entry.mode !== "skip");
    if (!Object.keys(interaction).length && !selected.length) {
      setError("Select an interaction field or a follow-up to change.");
      return;
    }
    if (selected.length > 20 || selected.some((entry) => entry.mode === "update" &&
      (!entry.id || !Object.keys(entry.fields).length))) {
      setError("Select at most 20 tasks and choose at least one field for each existing task.");
      return;
    }
    const followups = selected.map((entry) => ({
      ...(entry.id ? { id: entry.id } : {}),
      ...entry.fields,
      ...(entry.fields.assigned_to ? { assigned_to: Number(entry.fields.assigned_to) } : {}),
      ...(entry.fields.due_date ? { due_date: new Date(entry.fields.due_date).toISOString() } : {}),
    }));
    onReview({ revision: draft.revision, interaction, followups });
  }
  return (
    <form onSubmit={save}>
      <fieldset disabled={busy}>
        <legend>{old ? "Review changes to interaction #" + old.id : "Review new interaction"}</legend>
        <details>
          <summary>Read original transcript</summary>
          <p className="voice-text">{draft.transcript}</p>
        </details>
        {proposal.hcp_context && <p>HCP context: {proposal.hcp_context.quote}</p>}
        {old && <p>Choose the fields to update. Review any differences against the current values shown below.</p>}
        {Object.keys(labels).map((field) => (
          <InteractionField key={field} field={field} value={values[field]} include={selection.has(field)}
            existing={Boolean(old)} evidence={evidence[field]}
            current={field === "interaction_date" ? localTime(old?.interaction_date) :
              detailFields.includes(field) ? old?.details?.[field] : old?.[field]}
            change={(value) => { setDirty(true); setValues({ ...values, [field]: value }); }}
            toggle={(selected) => {
              setDirty(true);
              const next = new Set(selection);
              if (selected) next.add(field); else next.delete(field);
              setSelection(next);
            }} />
        ))}
        {proposal.recommendations.length > 0 && <section>
          <h4>AI recommendations</h4>
          <ul>{proposal.recommendations.map((item, index) => <li key={index}>{item}</li>)}</ul>
        </section>}
        {proposal.missing_information.length > 0 &&
          <p>Information to confirm: {proposal.missing_information.join(" · ")}</p>}
        <h4>Follow-up review</h4>
        {!proposal.commitments.length && !proposal.followup_recommendations?.length && (
          <p>No follow-up was identified in this recording. You can add one below.</p>
        )}
        {draft.baseline.followups_truncated && <p>Showing the 50 most recently updated accessible tasks.</p>}
        {entries.map((entry, index) => <FollowUpEditor key={index} entry={entry} user={user} tasks={tasks}
          change={(next) => {
            setDirty(true);
            setEntries(entries.map((value, i) => index === i ? next : value));
          }}
          remove={() => {
            setDirty(true);
            setEntries(entries.filter((_, i) => index !== i));
          }} />)}
        <button type="button" disabled={entries.length >= 40} onClick={() => {
          setDirty(true);
          setEntries([...entries, { mode: "new", fields: { notes: "", due_date: "", assigned_to: String(user.id), status: "pending" } }]);
        }}>Add follow-up</button>
      </fieldset>
      {error && <p role="alert">{error}</p>}
      {!dirty && gps.control}
      <div className="actions">
        <button type="submit" disabled={busy || !dirty}>Save review</button>
        <button type="button" className="primary" disabled={busy || dirty || !draft.review || gps.blocked}
          onClick={() => onApprove(gps.payload)}>
          Approve and apply
        </button>
      </div>
    </form>
  );
}
