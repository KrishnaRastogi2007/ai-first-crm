import { store, setUser } from "./store";
let tokens = null,
  refresh = null;
export function clearSession() {
  tokens = null;
  store.dispatch(setUser(null));
}
async function send(path, init, token) {
  const headers = new Headers(init.headers);
  if (token) headers.set("Authorization", "Bearer " + token);
  if (typeof init.body === "string")
    headers.set("Content-Type", "application/json");
  const r = await fetch("/api/v1/" + path, { ...init, headers });
  const data = r.status === 204 ? null : await r.json().catch(() => null);
  if (!r.ok)
    throw Object.assign(
      new Error(
        data?.error?.details
          ?.map?.((x) => x.field + ": " + x.message)
          .join(", ") ||
          data?.error?.message ||
          "Request failed (" + r.status + ")",
      ),
      { status: r.status },
    );
  return data;
}
export async function api(path, init = {}) {
  const original = tokens;
  try {
    return await send(path, init, original?.access_token);
  } catch (e) {
    if (e.status !== 401 || !original || path.startsWith("auth/")) throw e;
    if (tokens === original) {
      refresh ??= send("auth/refresh", {
        method: "POST",
        body: JSON.stringify({ refresh_token: original.refresh_token }),
      })
        .then((t) => {
          if (tokens === original) tokens = t;
        })
        .catch((err) => {
          if (tokens === original) clearSession();
          throw err;
        })
        .finally(() => {
          refresh = null;
        });
      await refresh;
    }
    if (!tokens) throw e;
    return send(path, init, tokens.access_token);
  }
}
export const write = (path, body, method = "POST", headers) =>
  api(path, { method, body: JSON.stringify(body), headers });
export async function login(email, password) {
  tokens = await send("auth/login", {
    method: "POST",
    body: new URLSearchParams({ username: email, password }),
  });
  store.dispatch(setUser(await api("users/me")));
}
export async function logout() {
  try {
    if (tokens)
      await write("auth/logout", { refresh_token: tokens.refresh_token });
  } finally {
    clearSession();
  }
}
