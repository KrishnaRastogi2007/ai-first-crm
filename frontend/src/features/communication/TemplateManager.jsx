import React, { useState } from "react";
import TemplateEditor from "./TemplateEditor";

export default function TemplateManager({ templates, fields, save, remove, disabled }) {
  const [editor, setEditor] = useState(null);
  const current = templates.find(template => template.id === editor);
  const editing = current || editor === "new";

  return <details className="whatsapp-section">
    <summary>Manage templates ({templates.length})</summary>
    <fieldset className="whatsapp-template-editor" disabled={disabled}>
      <button className="whatsapp-primary" type="button" onClick={() => setEditor("new")}>New template</button>
      {editing && <div className="whatsapp-template-edit-card">
        <h3>{current ? `Edit template ID ${current.id}` : "Create template"}</h3>
        <TemplateEditor key={current ? `${current.id}-${current.version}` : "new"} template={current}
          fields={fields} cancel={() => setEditor(null)}
          save={async (body) => {
            if (await save(body, current?.id)) setEditor(null);
          }} />
      </div>}
      {!templates.length && <p>No templates yet.</p>}
      <ul className="whatsapp-template-list">
        {templates.map(template => <li key={template.id}>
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
  </details>;
}
