import React, { useState, useEffect } from "react";
import {
  Plus,
  ChevronLeft,
  ChevronRight,
  Search,
  ArrowUpRight,
  Mic,
} from "lucide-react";
import { api, write } from "../app/api";
import AudioPanel from "../features/interactions/AudioPanel";
import InteractionForm from "../features/interactions/InteractionForm";
const fields = {
  hcps: ["name", "specialty", "organization", "email", "phone"],
  interactions: ["hcp_id", "subject", "interaction_type", "notes"],
  followups: ["interaction_id", "assigned_to", "due_date", "status", "notes"],
};
const columns = {
  hcps: ["name", "specialty", "organization", "assigned_to"],
  interactions: ["subject", "interaction_type", "interaction_date", "hcp_id"],
  followups: ["id", "assigned_to", "due_date", "status"],
  users: ["name", "email", "role", "is_active"],
  audit: ["created_at", "resource", "action", "actor_id"],
};
const options = {
  interaction_type: [
    "meeting",
    "call",
    "email",
    "visit",
    "video_call",
    "other",
  ],
  status: ["pending", "in_progress", "completed", "cancelled"],
  role: [
    "admin",
    "sales_manager",
    "field_representative",
    "compliance_officer",
  ],
};
const label = (k) => k.replaceAll("_", " ");
const show = (k, v) =>
  v == null
    ? "—"
    : typeof v === "object"
      ? JSON.stringify(v)
      : k.endsWith("_at") || ["due_date", "interaction_date"].includes(k)
        ? new Date(v).toLocaleString()
        : typeof v === "boolean"
          ? v
            ? "Active"
            : "Inactive"
          : String(v);
const singular = {
  hcps: "HCP",
  interactions: "interaction",
  followups: "follow-up",
};

function InteractionDetails({ record, canEdit, busy, onSummarize }) {
  const details = record.details ?? {};
  const canSummarize = [record.notes, details.topics, details.outcomes].some(
    value => value?.trim(),
  );
  const groups = [
    ["Attendees", details.attendees],
    ["Materials shared", details.materials],
    [
      "Samples distributed",
      details.samples?.map((sample) => sample.name + " × " + sample.quantity),
    ],
  ];
  return (
    <div>
      <h3>{record.subject}</h3>
      <p>
        {label(record.interaction_type)} ·{" "}
        {show("interaction_date", record.interaction_date)} · HCP #
        {record.hcp_id}
      </p>
      {details.sentiment && <p>Observed sentiment: {details.sentiment}</p>}
      <h3>Notes</h3>
      <p>{record.notes || "No notes recorded."}</p>
      {record.interaction_type.toLowerCase() === "meeting" && (
        <section>
          <h3>Meeting summary</h3>
          <p>
            {record.meeting_summary ||
              (canSummarize
                ? "A summary has not been generated yet."
                : "Add notes, topics or outcomes to generate a summary.")}
          </p>
          {!record.meeting_summary && canSummarize && canEdit && (
            <button disabled={busy} onClick={onSummarize}>
              {busy ? "Generating…" : "Generate summary"}
            </button>
          )}
        </section>
      )}
      {[
        ["Topics discussed", details.topics],
        ["Outcomes", details.outcomes],
      ].map(
        ([title, value]) =>
          value && (
            <section key={title}>
              <h3>{title}</h3>
              <p>{value}</p>
            </section>
          ),
      )}
      {groups.map(
        ([title, values]) =>
          values?.length > 0 && (
            <section key={title}>
              <h3>{title}</h3>
              <ul>
                {values.map((value, index) => (
                  <li key={index}>{value}</li>
                ))}
              </ul>
            </section>
          ),
      )}
      {details.transcript && (
        <details>
          <summary>Voice transcript</summary>
          <p>{details.transcript}</p>
        </details>
      )}
    </div>
  );
}
export default function Workspace({ page, title, user }) {
  const [index, turn] = useState(1),
    [search, filter] = useState(""),
    [searchBy, setSearchBy] = useState(page === "hcps" ? "keyword" : "subject"),
    [exact, setExact] = useState(false),
    [rev, reload] = useState(0),
    [result, setResult] = useState(null),
    [error, fail] = useState(""),
    [record, select] = useState(null),
    [mode, edit] = useState(""),
    [busy, setBusy] = useState(false),
    [cursors, cursor] = useState([null]);
  useEffect(() => {
    let active = true;
    setResult(null);
    fail("");
    const params = new URLSearchParams({ limit: "15" });
    if (page === "audit") {
      if (cursors[index - 1]) params.set("before", cursors[index - 1]);
    } else {
      params.set("page", index);
      if (search) {
        params.set(searchBy, search);
        if (exact && ["email", "organization"].includes(searchBy))
          params.set(searchBy + "_exact", "true");
      }
    }
    api(page + "?" + params)
      .then((r) => {
        if (active) setResult(r);
      })
      .catch((e) => {
        if (active) fail(e.message);
      });
    return () => {
      active = false;
    };
  }, [page, index, search, searchBy, exact, rev, cursors]);
  const rows = page === "audit" ? result : result?.items,
    admin = user.role === "admin",
    manager = admin || user.role === "sales_manager";
  function close() {
    select(null);
    edit("");
    fail("");
  }
  async function action(fn) {
    setBusy(true);
    fail("");
    try {
      await fn();
      close();
      reload((n) => n + 1);
    } catch (e) {
      fail(e.message);
    } finally {
      setBusy(false);
    }
  }
  async function submit(e) {
    e.preventDefault();
    const raw = Object.fromEntries(new FormData(e.target));
    const body = {};
    for (const [k, v] of Object.entries(raw)) {
      if (mode === "edit" && String(record[k] ?? "") === v) continue;
      if (!v && mode === "create") continue;
      body[k] = !v
        ? null
        : k.endsWith("_id") || k === "assigned_to"
          ? Number(v)
          : k === "due_date"
            ? new Date(v).toISOString()
            : v;
    }
    if (!Object.keys(body).length) {
      fail("Choose a field to change.");
      return;
    }
    if (mode === "edit" && page === "interactions")
      body.expected_updated_at = record.updated_at;
    const path =
      mode === "create"
        ? page
        : page +
          "/" +
          record.id +
          (mode === "assign" ? "/assignment" : mode === "role" ? "/role" : "");
    await action(() => write(path, body, mode === "create" ? "POST" : "PATCH"));
  }
  const formFields =
    mode === "role"
      ? ["role"]
      : mode === "assign"
        ? ["assigned_to"]
        : (fields[page] || []).filter(
            (k) =>
              !(mode === "edit" && page === "interactions" && k === "hcp_id"),
          );
  const editable =
    fields[page] &&
    !(page === "interactions" && !manager && record?.user_id !== user.id);
  return (
    <>
      <div className="heading">
        <div>
          <span className="eyebrow">COMMERCIAL OPERATIONS</span>
          <h1>{title}</h1>
        </div>
        {fields[page] && (
          <button
            className="primary"
            onClick={() => {
              select(null);
              edit("create");
            }}
          >
            <Plus size={17} />
            Add {singular[page]}
          </button>
        )}
      </div>
      <div className="card tablecard">
        <div className="toolbar">
          <h3>
            {page === "audit" ? "Recorded changes" : "Records"}{" "}
            {result?.total != null && <small>{result.total}</small>}
          </h3>
          {["hcps", "interactions"].includes(page) && (
            <div className="search">
              <select
                aria-label="Search by"
                value={searchBy}
                onChange={(e) => {
                  setSearchBy(e.target.value);
                  filter("");
                  setExact(false);
                  turn(1);
                }}
              >
                {(page === "hcps"
                  ? ["keyword", "name", "specialty", "email", "organization"]
                  : ["subject", "hcp_id"]
                ).map((k) => (
                  <option key={k} value={k}>
                    {label(k)}
                  </option>
                ))}
              </select>
              {["email", "organization"].includes(searchBy) && (
                <label>
                  <input
                    type="checkbox"
                    checked={exact}
                    onChange={(e) => {
                      setExact(e.target.checked);
                      turn(1);
                    }}
                  />
                  Exact match
                </label>
              )}
              <Search size={16} />
              <input
                type={searchBy === "hcp_id" ? "number" : "search"}
                aria-label="Search records"
                placeholder={"Search " + title.toLowerCase()}
                value={search}
                onChange={(e) => {
                  filter(e.target.value);
                  turn(1);
                }}
              />
            </div>
          )}
        </div>
        <div className="scroll">
          <table>
            <thead>
              <tr>
                {columns[page].map((k) => (
                  <th key={k}>{label(k)}</th>
                ))}
                <th>Details</th>
              </tr>
            </thead>
            <tbody>
              {rows?.map((r) => (
                <tr key={r.id}>
                  {columns[page].map((k) => (
                    <td key={k}>{show(k, r[k])}</td>
                  ))}
                  <td>
                    <button
                      aria-label={"Open record " + r.id}
                      disabled={busy}
                      onClick={async () => {
                        setBusy(true);
                        fail("");
                        try {
                          select(
                            page === "audit" ? r : await api(page + "/" + r.id),
                          );
                          edit("view");
                        } catch (e) {
                          fail(e.message);
                        } finally {
                          setBusy(false);
                        }
                      }}
                    >
                      <ArrowUpRight size={16} />
                    </button>
                    {page === "interactions" && (
                      <button
                        onClick={() => {
                          select(r);
                          edit("voice");
                        }}
                      >
                        <Mic size={16} /> Voice log
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {!rows?.length && (
          <p className="empty">
            {error
              ? "Unable to load records"
              : rows
                ? "No records found"
                : "Loading records…"}
          </p>
        )}
        <footer>
          <span>
            Page {index}
            {result?.pages ? " of " + result.pages : ""}
          </span>
          <button disabled={index <= 1} onClick={() => turn(index - 1)}>
            <ChevronLeft size={15} />
          </button>
          <button
            disabled={
              !rows?.length ||
              (page === "audit" ? rows.length < 15 : index >= result.pages)
            }
            onClick={() => {
              if (page === "audit")
                cursor([...cursors.slice(0, index), rows.at(-1).id]);
              turn(index + 1);
            }}
          >
            <ChevronRight size={15} />
          </button>
        </footer>
      </div>
      {error && !mode && <p role="alert">{error}</p>}
      {mode && (
        <dialog open aria-label="Record details">
          <div className="toolbar">
            <h2>
              {mode === "voice"
                ? "Voice log · " + record.subject
                : mode === "view"
                  ? "Record details"
                  : mode === "create"
                    ? "New " + singular[page]
                    : label(mode)}
            </h2>
            <button disabled={busy} onClick={close}>
              Close
            </button>
          </div>
          {error && <p role="alert">{error}</p>}
          {mode === "voice" ? (
            <AudioPanel
              record={record}
              onSave={(updated) => {
                select(updated);
                reload((n) => n + 1);
              }}
            />
          ) : mode === "view" ? (
            <>
              {page === "interactions" ? (
                <InteractionDetails
                  record={record}
                  canEdit={editable}
                  busy={busy}
                  onSummarize={async () => {
                    if (
                      !confirm(
                        "Send these meeting notes to Groq to generate a summary?",
                      )
                    )
                      return;
                    setBusy(true);
                    fail("");
                    try {
                      select(
                        await api("interactions/" + record.id + "/summary", {
                          method: "POST",
                        }),
                      );
                    } catch (e) {
                      fail(e.message);
                    } finally {
                      setBusy(false);
                    }
                  }}
                />
              ) : (
                <dl>
                  {Object.entries(record).map(([k, v]) => (
                    <React.Fragment key={k}>
                      <dt>{label(k)}</dt>
                      <dd>{show(k, v)}</dd>
                    </React.Fragment>
                  ))}
                </dl>
              )}
              <div className="actions">
                {editable && <button onClick={() => edit("edit")}>Edit</button>}
                {manager && page === "hcps" && (
                  <button onClick={() => edit("assign")}>Assign HCP</button>
                )}
                {fields[page] && (manager || page === "hcps") && (
                  <button
                    disabled={busy}
                    onClick={() =>
                      confirm("Delete this record?") &&
                      action(() =>
                        api(page + "/" + record.id, { method: "DELETE" }),
                      )
                    }
                  >
                    Delete
                  </button>
                )}
                {admin && page === "users" && record.id !== user.id && (
                  <>
                    <button onClick={() => edit("role")}>Change role</button>
                    <button
                      disabled={busy || record.is_active}
                      title={
                        record.is_active
                          ? "Deactivate this user before deletion"
                          : "Permanently delete this account"
                      }
                      onClick={() =>
                        confirm(
                          "Permanently delete " +
                            record.email +
                            " and their sign-in data? This cannot be undone.",
                        ) &&
                        action(() =>
                          api("users/" + record.id, { method: "DELETE" }),
                        )
                      }
                    >
                      Delete user
                    </button>
                    <button
                      disabled={busy}
                      onClick={() =>
                        confirm("Change account status?") &&
                        action(() =>
                          api(
                            "users/" +
                              record.id +
                              "/" +
                              (record.is_active ? "deactivate" : "activate"),
                            { method: "POST" },
                          ),
                        )
                      }
                    >
                      {record.is_active ? "Deactivate" : "Activate"}
                    </button>
                  </>
                )}
              </div>
              {page === "interactions" && (
                <AudioPanel
                  record={record}
                  onSave={(r) => {
                    select(r);
                    reload((n) => n + 1);
                  }}
                />
              )}
            </>
          ) : mode === "create" && page === "interactions" ? (
            <InteractionForm
              onBusyChange={setBusy}
              onSaved={() => {
                close();
                reload((n) => n + 1);
              }}
            />
          ) : (
            <form key={mode} onSubmit={submit}>
              {formFields.map((k) => (
                <label key={k}>
                  {label(k)}
                  {options[k] ? (
                    <select
                      name={k}
                      defaultValue={record?.[k] || options[k][0]}
                    >
                      {options[k].map((o) => (
                        <option key={o}>{o}</option>
                      ))}
                    </select>
                  ) : (
                    <input
                      name={k}
                      defaultValue={
                        record?.[k] ??
                        (k === "assigned_to" && mode === "create"
                          ? user.id
                          : "")
                      }
                      placeholder={
                        k === "due_date" ? "YYYY-MM-DDTHH:mm:ss+05:30" : ""
                      }
                      required={[
                        "name",
                        "specialty",
                        "subject",
                        "hcp_id",
                        "interaction_id",
                        "due_date",
                      ].includes(k)}
                      type={
                        k === "email"
                          ? "email"
                          : k.endsWith("_id") || k === "assigned_to"
                            ? "number"
                            : "text"
                      }
                    />
                  )}
                </label>
              ))}
              <button disabled={busy} className="primary">
                Save changes
              </button>
            </form>
          )}
        </dialog>
      )}
    </>
  );
}
