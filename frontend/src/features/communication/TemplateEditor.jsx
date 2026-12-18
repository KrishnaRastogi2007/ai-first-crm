import React, { useRef, useState } from "react";

const basicFields = { hcp_name: "Doctor name", rep_name: "Sender name" };

export default function TemplateEditor({ template, save, fields = basicFields }) {
  const [editing, edit] = useState(false);
  const [body, setBody] = useState("");
  const textarea = useRef(null);

  function insertField(field) {
    const input = textarea.current;
    const start = input.selectionStart;
    const end = input.selectionEnd;
    const token = "{{" + field + "}}";
    const next = body.slice(0, start) + token + body.slice(end);
    if (next.length > 1500) return;
    setBody(next);
    requestAnimationFrame(() => {
      input.focus();
      input.setSelectionRange(start + token.length, start + token.length);
    });
  }

  return <>
    <label><input type="checkbox" checked={editing} disabled={!template}
      onChange={e => {
        edit(e.target.checked);
        setBody(e.target.checked ? template.body : "");
      }} /> Edit selected template</label>
    <form key={String(editing)} onSubmit={e => {
      e.preventDefault();
      const data = new FormData(e.currentTarget);
      save({ name: data.get("name"), body, active: data.has("active"),
        ...(editing ? { version: template.version } : {}) }, editing);
    }}>
      <label>Name<input name="name" required maxLength={120} defaultValue={editing ? template.name : ""} /></label>
      <label>Message<textarea ref={textarea} name="body" required maxLength={1500}
        rows={5} value={body} onChange={e => setBody(e.target.value)} /></label>
      <small>{body.length}/1500 characters</small>
      <div className="whatsapp-template-fields">
        <strong>Insert dynamic field</strong>
        <p>Choose a field to insert it at the cursor. Fields are filled from the selected HCP, brochure or interaction at preview time.</p>
        <div className="whatsapp-actions">
          {Object.entries(fields).map(([field, label]) => <button key={field} type="button"
            disabled={body.length + field.length + 4 > 1500} onClick={() => insertField(field)}
            title={"{{" + field + "}}"}>{label}</button>)}
        </div>
      </div>
      <label><input name="active" type="checkbox" defaultChecked={!editing || template.active} /> Active</label>
      <button className="whatsapp-primary" disabled={!body.trim()}>{editing ? "Save changes" : "Create template"}</button>
    </form>
  </>;
}
