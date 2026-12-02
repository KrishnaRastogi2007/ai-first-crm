const acronyms = {
  ai: "AI",
  api: "API",
  crm: "CRM",
  hcp: "HCP",
  hcps: "HCPs",
  id: "ID",
  ip: "IP",
  url: "URL",
};

export function formatLabel(value) {
  return value
    .split(/[_\s]+/)
    .filter(Boolean)
    .map((word) => {
      const key = word.toLowerCase();
      return Object.hasOwn(acronyms, key) ? acronyms[key] : key[0].toUpperCase() + key.slice(1);
    })
    .join(" ");
}
