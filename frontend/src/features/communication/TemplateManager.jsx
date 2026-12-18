import React, { useState } from "react";
import TemplateEditor from "./TemplateEditor";

export default function TemplateManager({ templates, fields, save, remove, disabled, standalone = false }) {
  const [editor, setEditor] = useState(null);
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("");
  const current = templates.find(template => template.id === editor);
  const editing = current || editor === "new";
  const term = search.trim().toLowerCase();
  const visible = templates.filter(template =>
    (!term || String(template.id) === term || template.name.toLowerCase().includes(term)) &&
    (!status || template.active === (status === "active")));

  const content = <>
    <fieldset className="whatsapp-template-editor" disabled={disabled}>
      <div className="whatsapp-actions">
        <button className="whatsapp-primary" type="button" onClick={() => setEditor("new")}>New template</button>
      </div>
      {standalone && <div className="whatsapp-template-filters">
        <label>Search templates<input type="search" placeholder="Template ID or name" value={search} onChange={e => setSearch(e.target.value)} /></label>
        <label>Status<select value={status} onChange={e => setStatus(e.target.value)}>
          <option value="">All statuses</option><option value="active">Active</option><option value="inactive">Inactive</option>
        </select></label>
      </div>}
      {editing && <div className="whatsapp-template-edit-card">
        <h3>{current ? `Edit template ID ${current.id}` : "Create template"}</h3>
        <TemplateEditor key={current ? `${current.id}-${current.version}` : "new"} template={current}
          fields={fields} cancel={() => setEditor(null)}
          save={async (body) => {
            if (await save(body, current?.id)) setEditor(null);
          }} />
      </div>}
      {!visible.length && <p>{templates.length ? "No matching templates." : "No templates yet."}</p>}
      <ul className="whatsapp-template-list">
        {visible.map(template => <li key={template.id}>
          <div className="whatsapp-activity-top">
            <strong>{template.name}</strong>
            <span className="whatsapp-status" data-event={template.active ? "sent" : "abandoned"}>
              {template.active ? "Active" : "Inactive"}
            </span>
          </div>
          <small>Template ID {template.id} · Version {template.version}</small>
          <p>{template.body}</p>
          <div className="whatsapp-actions">
            <button type="button" onClick={() => setEditor(template.id)}>Edit</button>
            <button className="whatsapp-delete" type="button" onClick={async () => {
              if (window.confirm(`Delete template ID ${template.id} (${template.name})? Existing activity history will be retained.`)) {
                if (await remove(template) && editor === template.id) setEditor(null);
              }
            }}>Delete</button>
          </div>
        </li>)}
      </ul>
    </fieldset>
  </>;
  return standalone ? <section className="whatsapp-section">{content}</section> :
    <details className="whatsapp-section"><summary>Manage templates ({templates.length})</summary>{content}</details>;
}
