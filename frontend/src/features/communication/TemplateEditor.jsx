import React, { useState } from "react";

export default function TemplateEditor({ template, save }) {
  const [editing, edit] = useState(false);
  return <><label><input type="checkbox" checked={editing} disabled={!template}
    onChange={e => edit(e.target.checked)} /> Edit selected template</label>
    <form key={String(editing)} onSubmit={e => {
      e.preventDefault();
      const data = new FormData(e.currentTarget);
      save({ name: data.get("name"), body: data.get("body"), active: data.has("active"),
        ...(editing ? { version: template.version } : {}) }, editing);
    }}>
      <label>Name<input name="name" required maxLength={120} defaultValue={editing ? template.name : ""} /></label>
      <label>Message<textarea name="body" required maxLength={1500} defaultValue={editing ? template.body : ""} /></label>
      <small>Available fields: {"{{hcp_name}}, {{rep_name}}"}</small>
      <label><input name="active" type="checkbox" defaultChecked={!editing || template.active} /> Active</label>
      <button>{editing ? "Save changes" : "Create template"}</button>
    </form></>;
}
