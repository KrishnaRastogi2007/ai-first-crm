
import { store, setUser } from "./store";

const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || "").trim().replace(/\/+$/, "");

let tokens = null,
  refresh = null;

let session = new AbortController();

export function clearSession() {
  session.abort();
  session = new AbortController();
  tokens = null;
  refresh = null;
  store.dispatch(setUser(null));
}

async function send(path, init, token) {
  const { responseType, ...request } = init;
  const headers = new Headers(init.headers);

  if (token) headers.set("Authorization", "Bearer " + token);

  if (typeof init.body === "string")
    headers.set("Content-Type", "application/json");

  const r = await fetch(API_BASE_URL + (path.startsWith("v2/") ? "/api/" : "/api/v1/") + path, {
    ...request,
    headers,
    redirect: "error",
    cache: "no-store",
    credentials: "omit",
  });

  if (r.ok && responseType === "blob") return r.blob();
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
  const { signal } = session;

  init = {
    ...init,
    signal: init.signal
      ? AbortSignal.any([signal, init.signal])
      : signal,
  };

  try {
    return await send(path, init, original?.access_token);
  } catch (e) {
    if (
      signal.aborted ||
      e.status !== 401 ||
      !original ||
      path.startsWith("auth/")
    )
      throw e;

    if (tokens === original) {
      refresh ??= send("auth/refresh", {
        method: "POST",
        signal,
        body: JSON.stringify({
          refresh_token: original.refresh_token,
        }),
      })
        .then((t) => {
          if (tokens === original) tokens = t;
        })
        .catch((err) => {
          if (tokens === original) clearSession();
          throw err;
        })
        .finally(() => {
          if (!signal.aborted) refresh = null;
        });

      await refresh;
    }

    if (signal.aborted || !tokens) throw e;

    return send(path, init, tokens.access_token);
  }
}

export const write = (path, body, method = "POST", headers) =>
  api(path, { method, body: JSON.stringify(body), headers });

export async function login(email, password) {
  clearSession();

  const { signal } = session;

  const issued = await send("auth/login", {
    method: "POST",
    body: new URLSearchParams({ username: email, password }),
    signal,
  });

  if (signal.aborted) return;

  tokens = issued;

  try {
    const user = await api("users/me");

    if (!signal.aborted) store.dispatch(setUser(user));
  } catch (error) {
    if (!signal.aborted) clearSession();
    throw error;
  }
}

export async function logout() {
  const { signal } = session;

  try {
    await refresh;

    if (signal.aborted) return;

    if (tokens)
      await write("auth/logout", {
        refresh_token: tokens.refresh_token,
      });
  } finally {
    if (!signal.aborted) clearSession();
  }
}
