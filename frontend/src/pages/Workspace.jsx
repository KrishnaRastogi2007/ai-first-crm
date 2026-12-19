import React, { useState, useEffect } from "react";
import {
  Plus,
  ChevronLeft,
  ChevronRight,
  Search,
  ArrowUpRight,
  Mic,
  FileSpreadsheet,
} from "lucide-react";
import { api, write } from "../app/api";
import AudioPanel from "../features/interactions/AudioPanel";
import WhatsAppPanel, { WhatsAppIcon } from "../features/communication/WhatsAppPanel";
import BulkWhatsApp from "../features/communication/BulkWhatsApp";
import ProductPicker from "../features/interactions/ProductPicker";
import { useVisitCheckIn, VisitLocation } from "../features/interactions/VisitCheckIn";
import { VisitTools, VisitOverview } from "../features/interactions/VisitMaps";
import InteractionForm from "../features/interactions/InteractionForm";
import ReviewPanel from "../features/compliance/ReviewPanel";
import SpecializationPicker from "../features/hcps/SpecializationPicker";
import HCPImportDialog from "../features/dataTransfer/HCPImportDialog";
import { formatLabel as label } from "../utils/formatLabel";
import "./Workspace.css";
function productLabels(items) {
  return items.map(({ id, name }) => name + " (Product ID " + id + ")").join(", ");
}

function auditValue(key, value) {
  if (value == null) return "-";
  if (key === "discussed_products" && Array.isArray(value)) return productLabels(value);
  return typeof value === "object" ? JSON.stringify(value) : String(value);
}

const fields = {
  hcps: ["registration_number", "registration_source", "name", "organization", "email", "phone"],
  interactions: ["hcp_id", "subject", "interaction_type", "notes"],
  followups: ["interaction_id", "assigned_to", "due_date", "status", "notes"],
};
const columns = {
  hcps: ["id", "name", "specializations", "organization", "assigned_to"],
  interactions: ["id", "subject", "interaction_type", "interaction_date", "hcp_id"],
  followups: ["id", "assigned_to", "due_date", "status"],
  users: ["id", "name", "email", "phone", "role", "is_active"],
  audit: ["created_at", "resource", "record_id", "action", "actor_name", "actor_role"],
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
const formattedValues = new Set(["role", "status", "interaction_type", "resource", "action", "source"]);
const userSearchFields = { name: "Name", email: "Email", phone: "Phone Number", user_id: "User ID" };
const hcpFieldLimits = { name: 50, email: 50, phone: 32, organization: 100, registration_number: 100, registration_source: 200 };
const hcpFieldRules = {
  name: [value => /\p{L}/u.test(value) && /^[\p{L}\p{M} .,'’\-]+$/u.test(value), "Enter a valid HCP name using letters."],
  email: [value => !/^gmail\.com/i.test(value) && /@gmail\.com$/i.test(value), "Check the Gmail username and put @gmail.com at the end."],
  phone: [value => /^(?:[0-9]{10}|\+[1-9][0-9]{6,14})$/.test(value.replace(/[ ()-]/g, "")),
    "Enter a 10-digit Indian number or include + and the country code."],
  organization: [value => /\p{L}/u.test(value) && /^[\p{L}\p{M}\p{Nd} .,'’/()&+\-]+$/u.test(value), "Enter a valid organization name."],
};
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
          : formattedValues.has(k) ? label(String(v)) : String(v);
const showHcpAssignee = (hcp) =>
  hcp.assigned_to_name ? `${hcp.assigned_to_name} (#${hcp.assigned_to})` : show("assigned_to", hcp.assigned_to);
const singular = {
  hcps: "HCP",
  interactions: "interaction",
  followups: "follow-up",
};

function InteractionDetails({ record, internal, canEdit, busy, onSummarize }) {
  const details = record.details ?? {};
  const canSummarize = [record.notes, details.topics, details.outcomes, details.sentiment]
    .some(value => value?.trim()) || [record.discussed_products, details.attendees, details.materials, details.samples]
    .some(items => items?.length);
  const groups = [
    ["Attendees", details.attendees],
    ["Materials shared", details.materials],
    [
      "Samples distributed",
      details.samples?.map((sample) => sample.name + (sample.quantity == null ? " (quantity unspecified)" : " × " + sample.quantity)),
    ],
  ];
  return (
    <div>
      <h3>{record.subject}</h3>
      {record.discussed_products?.length > 0 && (
        <p><strong>Products discussed:</strong> {productLabels(record.discussed_products)}</p>
      )}
      <p>
        {label(record.interaction_type)} ·{" "}
        {show("interaction_date", record.interaction_date)} · HCP #
        {record.hcp_id}
      </p>
      {internal && <><VisitLocation record={record} /><VisitTools key={record.id} record={record} /></>}
      {details.sentiment && <p>Observed sentiment: {label(details.sentiment)}</p>}
      <h3>Notes</h3>
      <p>{record.notes || "No notes recorded."}</p>
      {(record.meeting_summary || record.interaction_type.toLowerCase() === "meeting") && (
        <section>
          <h3>Meeting Summary</h3>
          <p>
            {record.meeting_summary ||
              (canSummarize
                ? "A summary has not been generated yet."
                : "Add notes, products or discussion details to generate a summary.")}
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
      {details.voice_facts?.length > 0 && (
        <section>
          <h3>Reviewed meeting facts</h3>
          <ul>{details.voice_facts.map((fact, index) =>
            <li key={index}><strong>{label(fact.kind)}</strong> · {fact.text}</li>)}</ul>
        </section>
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
  const officer = user.role === "compliance_officer";
  const [bulkConfig, setBulkConfig] = useState(null);
  const [bulkSelected, setBulkSelected] = useState([]);
  const [bulkOpen, setBulkOpen] = useState(false);
  const canBulk = page === "hcps" && !officer;
  useEffect(() => {
    setBulkSelected([]);
    setBulkOpen(false);
    setBulkConfig(null);
    if (!canBulk) return;
    const controller = new AbortController();
    api("v2/whatsapp/config", { signal: controller.signal })
      .then(config => setBulkConfig(config.bulk_enabled === false ? null : config))
      .catch(() => {});
    return () => controller.abort();
  }, [canBulk, user.id, user.role]);
  function toggleBulk(id) {
    setBulkSelected(current => current.includes(id) ? current.filter(value => value !== id)
      : current.length < (bulkConfig?.max_batch_size ?? 50) ? [...current, id] : current);
  }
  const internal = ["admin", "sales_manager", "compliance_officer"].includes(user.role);
  const [followupStatus, setFollowupStatus] = useState("");
  const [reviewStatus, setReviewStatus] = useState("");
  const [auditFilters, setAuditFilters] = useState({});
  const [index, turn] = useState(1),
    [search, filter] = useState(""),
    [searchBy, setSearchBy] = useState(page === "hcps" ? "keyword" : page === "users" ? "name" : "subject"),
    [userRole, setUserRole] = useState(""),
    [userStatus, setUserStatus] = useState(""),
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
      for (const [key, value] of Object.entries(auditFilters)) if (value) params.set(key, value);
      if (cursors[index - 1]) params.set("before", cursors[index - 1]);
    } else {
      params.set("page", index);
      if (page === "followups" && followupStatus) params.set("status", followupStatus);
      if (page === "interactions" && reviewStatus) params.set("compliance_status", reviewStatus);
      if (page === "users" && user.role === "admin") {
        const value = search.trim();
        if (value && (searchBy !== "phone" || /[0-9]/.test(value))) params.set(searchBy, value);
        if (userRole) params.set("role", userRole);
        if (userStatus) params.set("is_active", userStatus);
      } else if (page !== "users" && search) {
        params.set(searchBy, search);
        if (exact && ["email", "organization"].includes(searchBy))
          params.set(searchBy + "_exact", "true");
      }
    }
    api(page + "?" + params)
      .then((r) => {
        if (!active) return;
        if (page === "users" && index > Math.max(1, r.pages)) {
          turn(Math.max(1, r.pages));
          return;
        }
        setResult(r);
      })
      .catch((e) => {
        if (active) fail(e.message);
      });
    return () => {
      active = false;
    };
  }, [page, index, followupStatus, reviewStatus, auditFilters, search, searchBy, exact, rev, cursors, userRole, userStatus, user.role]);
  const rows = page === "audit" ? result : result?.items,
    admin = user.role === "admin",
    manager = admin || user.role === "sales_manager";
  const [editKind, setEditKind] = useState("");
  const editGps = useVisitCheckIn(
    mode === "edit" && page === "interactions" && record?.interaction_type !== "visit"
      ? editKind : null,
    record?.id,
  );
  function close() {
    setEditKind("");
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
  async function showSavedInteraction({ interaction_id }) {
    setBusy(true);
    fail("");
    try {
      select(await api("interactions/" + interaction_id));
      edit("view");
      reload((n) => n + 1);
    } catch (error) {
      fail(error.message);
    } finally {
      setBusy(false);
    }
  }
  async function submit(e) {
    e.preventDefault();
    if (editGps.blocked) return;
    const raw = Object.fromEntries(new FormData(e.target));
    const body = { ...editGps.payload };
    for (const [k, rawValue] of Object.entries(raw)) {
      if (k === "product_ids") {
        const previous = JSON.stringify((record?.discussed_products ?? []).map(product => product.id));
        if (rawValue !== previous) body[k] = JSON.parse(rawValue);
        continue;
      }
      if (k === "specialization_ids") {
        const previous = JSON.stringify((record?.specializations ?? []).map(({ id }) => id));
        if (mode === "create" || previous !== rawValue) body[k] = JSON.parse(rawValue);
        continue;
      }
      if (mode === "edit" && String(record[k] ?? "") === rawValue) continue;
      const v = page === "hcps" ? rawValue.trim() : rawValue;
      if (page === "hcps" && hcpFieldRules[k] && (v || k === "name")) {
        const [valid, message] = hcpFieldRules[k];
        if (!valid(v)) {
          fail(message);
          return;
        }
      }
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
  const tableColumns = officer && page === "users" ? ["id", "name", "role", "is_active"] : columns[page];
  const editable =
    !officer && fields[page] &&
    !(page === "interactions" && !manager && record?.user_id !== user.id);
  return (
    <>
      <div className="heading workspace-heading">
        <div>
          <h1>{title}</h1>
        </div>
        {!officer && fields[page] && (
          <div className="heading-actions">
            {page === "hcps" && (manager || user.role === "field_representative") && (
              <button type="button" className="hcp-import-action" onClick={() => edit("import-hcps")}>
                <FileSpreadsheet size={21} aria-hidden="true" />
                <span><strong>Import HCPs</strong><small>CSV / Excel · Bulk upload</small></span>
              </button>
            )}
            {page === "interactions" && (
              <button type="button" onClick={() => {
                select(null);
                edit("voice-create");
              }}>
                <Mic size={16} /> New voice log
              </button>
            )}
            <button className="primary" onClick={() => {
              select(null);
              edit("create");
            }}>
              <Plus size={17} />
              Add {singular[page]}
            </button>
          </div>
        )}
      </div>
      {page === "interactions" && internal && <VisitOverview key={JSON.stringify(rows?.map(r => r.id))} rows={rows ?? []} />}
      <div className="card tablecard workspace-table">
        <div className="toolbar">
          <h3>
            {page === "audit" ? "Recorded changes" : "Records"}{" "}
            {result?.total != null && <small>{result.total}</small>}
          </h3>
          {page === "users" && admin && (
            <div className="search user-search">
              <select aria-label="Search users by" value={searchBy} onChange={(event) => {
                setSearchBy(event.target.value);
                filter("");
                turn(1);
              }}>
                {Object.entries(userSearchFields).map(([key, name]) => <option key={key} value={key}>{name}</option>)}
              </select>
              <input
                aria-label="Search users"
                placeholder={userSearchFields[searchBy]}
                type={searchBy === "phone" ? "tel" : "search"}
                inputMode={searchBy === "user_id" ? "numeric" : undefined}
                maxLength={{ name: 100, email: 150, phone: 40, user_id: 10 }[searchBy]}
                value={search}
                onChange={(event) => {
                  const value = event.target.value;
                  if (searchBy === "user_id" && value && (!/^\d+$/.test(value) || Number(value) < 1 || Number(value) > 2147483647)) return;
                  if (searchBy === "phone" && !/^[+0-9 ().-]*$/.test(value)) return;
                  filter(value);
                  turn(1);
                }}
              />
              <select aria-label="Filter by role" value={userRole} onChange={(event) => {
                setUserRole(event.target.value);
                turn(1);
              }}>
                <option value="">All roles</option>
                {options.role.map((role) => <option key={role} value={role}>{label(role)}</option>)}
              </select>
              <select aria-label="Filter by account status" value={userStatus} onChange={(event) => {
                setUserStatus(event.target.value);
                turn(1);
              }}>
                <option value="">All statuses</option>
                <option value="true">Active</option>
                <option value="false">Inactive</option>
              </select>
            </div>
          )}
          {page === "audit" && (
            <div className="compliance-filters">
              {[
                ["actor", "Actor name", "search"], ["from_date", "From date (UTC)", "date"], ["to_date", "To date (UTC)", "date"],
                ["role", "Actor role", ["admin", "sales_manager", "field_representative", "compliance_officer"]],
                ["action", "Action", ["INSERT", "UPDATE", "DELETE", "READ"]],
              ].map(([key, title, input]) => {
                const change = e => { setAuditFilters({ ...auditFilters, [key]: e.target.value }); cursor([null]); turn(1); };
                return <label key={key}>{title}{Array.isArray(input) ?
                  <select value={auditFilters[key] || ""} onChange={change}>
                    <option value="">All</option>
                    {input.map(value => <option key={value} value={value}>{label(value)}</option>)}
                  </select> : <input type={input} maxLength={100} value={auditFilters[key] || ""} onChange={change} />}
                </label>;
              })}
            </div>
          )}
          {page === "followups" && (
            <label>Follow-up status
              <select value={followupStatus} onChange={e => { setFollowupStatus(e.target.value); turn(1); }}>
                <option value="">All statuses</option>
                {options.status.map(value => <option key={value} value={value}>{label(value)}</option>)}
              </select>
            </label>
          )}
          {page === "interactions" && internal && (
            <label>Compliance status
              <select value={reviewStatus} onChange={e => { setReviewStatus(e.target.value); turn(1); }}>
                <option value="">All reviews</option>
                <option value="pending_review">Pending Review</option>
                <option value="verified">Verified</option>
                <option value="flagged">Flagged</option>
              </select>
            </label>
          )}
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
                  : ["subject", "interaction_id", "hcp_id"]
                ).map((k) => (
                  <option key={k} value={k}>
                    {k === "interaction_id" ? "Interaction ID" : label(k)}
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
                inputMode={searchBy === "interaction_id" ? "numeric" : undefined}
                aria-label="Search records"
                placeholder={searchBy === "interaction_id" ? "Enter interaction ID" : "Search " + title}
                value={search}
                onChange={(e) => {
                  const value = e.target.value;
                  if (searchBy === "interaction_id" && value &&
                      (!/^\d{1,10}$/.test(value) || Number(value) < 1 || Number(value) > 2147483647)) return;
                  filter(value);
                  turn(1);
                }}
              />
            </div>
          )}
        </div>
        {canBulk && bulkConfig && <div className="whatsapp-bulk-bar">
          <span>{bulkSelected.length} / {bulkConfig.max_batch_size} selected</span>
          <button type="button" className="whatsapp-row-action" disabled={!bulkSelected.length || busy}
            onClick={() => setBulkOpen(true)}><WhatsAppIcon /> Bulk WhatsApp ({bulkSelected.length} Selected)</button>
          <button type="button" disabled={!bulkSelected.length} onClick={() => setBulkSelected([])}>Clear selection</button>
        </div>}
        <div className="scroll">
          <table>
            <thead>
              <tr>
                {canBulk && bulkConfig && <th scope="col">Select</th>}
                {tableColumns.map((k) => (
                  <th key={k} scope="col">{page === "users" && k === "is_active" ? "Account Status" : label(k)}</th>
                ))}
                <th scope="col">Actions</th>
              </tr>
            </thead>
            <tbody>
              {rows?.map((r) => (
                <tr key={r.id}>
                  {canBulk && bulkConfig && <td><input className="whatsapp-bulk-check" type="checkbox"
                    aria-label={`Select ${r.name} for bulk WhatsApp`} checked={bulkSelected.includes(r.id)}
                    disabled={!bulkSelected.includes(r.id) && bulkSelected.length >= bulkConfig.max_batch_size}
                    onChange={() => toggleBulk(r.id)} /></td>}
                  {tableColumns.map((k) => (
                    <td key={k}>
                      {page === "users" && k === "is_active" ? (
                        <span className={r.is_active ? "account-status is-active" : "account-status"}>
                          {show(k, r[k])}
                        </span>
                      ) : k === "id" ? <span className="workspace-id">{r.id}</span>
                        : k === "status" ? <span className="workspace-status">{show(k, r[k])}</span>
                        : page === "users" && k === "role" && r.is_protected_admin
                          ? <span className="account-protected">Protected Admin</span>
                        : ["name", "subject"].includes(k) ? <strong>{show(k, r[k])}</strong>
                        : page === "hcps" && k === "assigned_to" ? showHcpAssignee(r)
                        : k === "specializations" ? (r.specializations ?? []).map(({ name }) => name).join(", ") || r.specialty || "Not specified"
                          : show(k, r[k])}
                    </td>
                  ))}
                  <td className="workspace-row-actions">
                    {page === "hcps" && (manager || user.role === "field_representative") && (
                      <button type="button" className="whatsapp-row-action" disabled={busy}
                        aria-label={"WhatsApp " + r.name} title="WhatsApp"
                        onClick={() => { fail(""); select(r); edit("whatsapp"); }}>
                        <WhatsAppIcon />
                      </button>
                    )}
                    <button
                      aria-label={"Details for record " + r.id}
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
                      <ArrowUpRight size={15} aria-hidden="true" /> Details
                    </button>
                    {!officer && page === "interactions" && (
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
          <button aria-label="Previous page" disabled={index <= 1} onClick={() => turn(index - 1)}>
            <ChevronLeft size={15} />
          </button>
          <button
            aria-label="Next page"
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
      {mode === "import-hcps" && <HCPImportDialog selfAssigned={user.role === "field_representative"} onClose={close} onImported={() => { turn(1); reload(value => value + 1); }} />}
      {bulkOpen && <BulkWhatsApp config={bulkConfig} hcpIds={bulkSelected}
        onClose={() => setBulkOpen(false)} />}
      {mode && mode !== "import-hcps" && (
        <dialog open className={mode === "whatsapp" ? "whatsapp-dialog" : undefined}
          aria-label={mode === "whatsapp" ? "WhatsApp message" : "Record details"}>
          <div className="toolbar">
            <h2>
              {mode === "whatsapp" ? "WhatsApp" : mode === "voice"
                ? "Voice log · " + record.subject
                : mode === "view"
                  ? "Record details"
                  : mode === "create"
                    ? "New " + singular[page]
                    : mode === "voice-create" ? "New voice log" : label(mode)}
            </h2>
            <button disabled={busy} onClick={close}>
              Close
            </button>
          </div>
          {error && <p role="alert">{error}</p>}
          {mode === "whatsapp" ? (
            <WhatsAppPanel key={record.id} hcpId={record.id} hcpName={record.name} admin={admin} />
          ) : mode === "voice" ? (
            <AudioPanel
              record={record}
              user={user}
              onBusyChange={setBusy}
              onSave={showSavedInteraction}
            />
          ) : mode === "view" ? (
            <>
              {page === "interactions" ? (
                <InteractionDetails
                  internal={internal}
                  record={record}
                  canEdit={editable}
                  busy={busy}
                  onSummarize={async () => {
                    if (
                      !confirm(
                        "Send meeting notes, date, products, attendee names, materials, samples, sentiment and outcomes to Groq for a summary?",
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
              ) : page === "audit" ? (
                <section className="card compliance-panel">
                  <h3>{label(record.resource)} #{record.record_id}</h3>
                  <p>{record.actor_name || (record.actor_id ? "User #" + record.actor_id : "System")}
                    {record.actor_role && " · " + label(record.actor_role)}
                    {" · "}{label(record.action)}{" · "}{show("created_at", record.created_at)}
                  </p>
                  {Object.keys(record.changes || {}).length ? (
                    <div className="scroll"><table>
                      <thead><tr><th>Field</th><th>Before</th><th>After</th></tr></thead>
                      <tbody>{Object.entries(record.changes).map(([key, value]) => (
                        <tr key={key}><th scope="row">{label(key)}</th>
                          {key === "gps_verified" ? <td colSpan={2}>{value ? "Yes" : "No"}</td>
                            : value?.changed ? <td colSpan={2}>Changed</td> : <>
                            <td>{auditValue(key, value?.old)}</td>
                            <td>{auditValue(key, value?.new)}</td>
                          </>}
                        </tr>
                      ))}</tbody>
                    </table></div>
                  ) : <p>No field values available for this event.</p>}
                </section>
              ) : (
                <dl>
                  {Object.entries(record).filter(([k, v]) => k !== "is_protected_admin" &&
                    (page !== "hcps" || (k !== "assigned_to_name" && (k !== "specialty" || v)))).map(([k, v]) => (
                    <React.Fragment key={k}>
                      <dt>{label(k)}</dt>
                      <dd>{page === "hcps" && k === "assigned_to" ? showHcpAssignee(record)
                        : k === "specializations" ? v.map(({ name }) => name).join(", ") || "Not specified"
                          : show(k, v)}</dd>
                    </React.Fragment>
                  ))}
                </dl>
              )}
              {page === "interactions" && internal && (
                <ReviewPanel key={record.id} id={record.id} editable={officer} onSave={() => reload(v => v + 1)} />
              )}
              <div className="actions">
                {editable && <button onClick={() => edit("edit")}>Edit</button>}
                {manager && page === "hcps" && (
                  <button onClick={() => edit("assign")}>Assign HCP</button>
                )}
                {!officer && fields[page] && (manager || page === "hcps") && (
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
                {admin && page === "users" && record.is_protected_admin && (
                  <p className="account-protected">Initial administrator · Protected account</p>
                )}
                {admin && page === "users" && record.id !== user.id && !record.is_protected_admin && (
                  <>
                    <button disabled={busy} onClick={() => edit("role")}>Change role</button>
                    <button
                      disabled={busy}
                      title="Delete this account if it has no linked CRM records"
                      onClick={() =>
                        confirm(
                          "Permanently delete " +
                            record.email +
                            " and their sign-in data? " +
                            (record.is_active ? "This active account will lose access immediately if deletion succeeds. " : "") +
                            "This cannot be undone.",
                        ) &&
                        action(() =>
                          api("users/" + record.id + (record.is_active ? "?delete_active=true" : ""), { method: "DELETE" }),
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
              {page === "interactions" && editable &&
                <button type="button" onClick={() => edit("voice")}><Mic size={16} /> Voice log</button>}
            </>
          ) : page === "interactions" && ["create", "voice-create"].includes(mode) ? (
            <InteractionForm
              user={user}
              voiceOnly={mode === "voice-create"}
              onBusyChange={setBusy}
              onSaved={showSavedInteraction}
            />
          ) : (
            <form key={mode} onSubmit={submit}>
              {formFields.map((k) => (
                <label key={k}>
                  {label(k)}
                  {options[k] ? (
                    <select
                      name={k}
                      onChange={k === "interaction_type" ? e => setEditKind(e.target.value) : undefined}
                      defaultValue={record?.[k] || options[k][0]}
                    >
                      {options[k].map((o) => (
                        <option key={o} value={o}>{label(o)}</option>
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
                        k === "due_date" ? "YYYY-MM-DDTHH:mm:ss+05:30"
                          : page === "hcps" && k === "email" ? "name@gmail.com"
                            : undefined
                      }
                      maxLength={page === "hcps" ? hcpFieldLimits[k] : undefined}
                      inputMode={page === "hcps" && k === "phone" ? "tel" : undefined}
                      aria-describedby={page === "hcps" && k === "phone" ? "hcp-phone-hint" : undefined}
                      onBeforeInput={page === "hcps" && k === "phone" ? (event) => {
                        if (event.data && /[^0-9+ ()-]/.test(event.data)) event.preventDefault();
                      } : undefined}
                      onPaste={page === "hcps" && k === "phone" ? (event) => {
                        if (/[^0-9+ ()-]/.test(event.clipboardData.getData("text").trim())) {
                          event.preventDefault();
                          fail(hcpFieldRules.phone[1]);
                        }
                      } : undefined}
                      required={(page === "hcps" && mode === "create" && k === "email") || [
                        "name",
                        "subject",
                        "hcp_id",
                        "interaction_id",
                        "due_date",
                      ].includes(k)}
                      type={
                        k === "email"
                          ? "email"
                          : page === "hcps" && k === "phone" ? "tel"
                          : k.endsWith("_id") || k === "assigned_to"
                            ? "number"
                            : "text"
                      }
                    />
                  )}
                  {page === "hcps" && k === "phone" && (
                    <small id="hcp-phone-hint">For India, enter 10 digits. For other countries, include + and the country code.</small>
                  )}
                </label>
              ))}
              {editGps.control}
              {page === "interactions" && mode === "edit" && (
                <ProductPicker key={record.id} initial={record.discussed_products ?? []} disabled={busy} />
              )}
              {page === "hcps" && ["create", "edit"].includes(mode) && (
                <SpecializationPicker selected={record?.specializations} legacy={record?.specialty}
                  admin={user.role === "admin"} disabled={busy} />
              )}
              <button disabled={busy || editGps.blocked} className="primary">
                Save changes
              </button>
            </form>
          )}
        </dialog>
      )}
    </>
  );
}
