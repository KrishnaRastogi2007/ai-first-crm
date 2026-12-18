import { api, write } from "../../app/api";

const path = "v2/whatsapp/templates";

export function saveTemplate(body, id) {
  return write(id ? `${path}/${id}` : path, body, id ? "PUT" : "POST");
}

export function deleteTemplate(template) {
  return api(`${path}/${template.id}?version=${template.version}`, { method: "DELETE" });
}
