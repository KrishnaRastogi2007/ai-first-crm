import { store, setUser } from "./store";

const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || "").trim().replace(/\/+$/, "");
const SESSION_HINT = "svr-crm-browser-session";

let tokens = null;
let refresh = null;
let session = new AbortController();

function setSessionHint(value) {
  try {
    if (value) localStorage.setItem(SESSION_HINT, value);
    else localStorage.removeItem(SESSION_HINT);
  } catch { /* Browser storage can be disabled; cookie remains authoritative. */ }
}

function hasSessionHint() {
  try { return Boolean(localStorage.getItem(SESSION_HINT)); }
  catch { return true; }
}

function resetMemory() {
  session.abort();
  session = new AbortController();
  tokens = null;
  refresh = null;
  store.dispatch(setUser(null));
}

export function clearSession() {
  resetMemory();
  setSessionHint(null);
  try { sessionStorage.removeItem("svr-crm-active-page"); } catch { /* Optional preference. */ }
}

// A login or sign-out in another tab changes the browser-wide cookie.
// Reload those tabs so a previous user's profile cannot be paired with a new token.
window.addEventListener("storage", event => {
  if (event.key === SESSION_HINT && event.oldValue !== event.newValue) window.location.reload();
});

async function send(path, init, token) {
  const { responseType, browserSession, ...request } = init;
  const headers = new Headers(init.headers);

  if (token) headers.set("Authorization", "Bearer " + token);
  if (typeof init.body === "string") headers.set("Content-Type", "application/json");
  if (browserSession) headers.set("X-CRM-Session", "1");

  const base = browserSession ? "" : API_BASE_URL;
  let r;
  try {
    r = await fetch(base + (path.startsWith("v2/") ? "/api/" : "/api/v1/") + path, {
      ...request,
      headers,
      redirect: "error",
      cache: "no-store",
      credentials: browserSession ? "same-origin" : "omit",
    });
  } catch (error) {
    if (error.name === "AbortError") throw error;
    throw new Error("Cannot reach the server. It may be starting; please retry shortly.");
  }

  if (r.ok && responseType === "blob") return r.blob();
  const data = r.status === 204 ? null : await r.json().catch(() => null);

  if (!r.ok) {
    const retryAfter = r.headers.get("Retry-After");
    const message = r.status === 429
      ? `Too many requests. Please retry ${retryAfter ? `in ${retryAfter} seconds` : "shortly"}.`
      : r.status === 502 || r.status === 503 || r.status === 504
        ? "Server temporarily unavailable. Please retry shortly."
        : data?.error?.details?.map?.(x => x.field + ": " + x.message).join(", ") ||
          data?.error?.message || `Request failed (${r.status})`;
    throw Object.assign(new Error(message), { status: r.status });
  }
  if (browserSession && path.endsWith("/logout") && r.status !== 204) {
    throw new Error("Sign-out endpoint is unavailable. Please retry.");
  }
  return data;
}

// Rotating refresh tokens are shared through a cookie. Serialize session operations
// across browser tabs where Web Locks is available to prevent refresh-token replay.
function withSessionLock(operation) {
  return navigator.locks?.request ? navigator.locks.request("svr-crm-session", operation) : operation();
}

async function browserRequest(action, body) {
  const result = await withSessionLock(() => send(`auth/browser/${action}`, {
    method: "POST", browserSession: true, body,
  }));
  if (action !== "logout" && typeof result?.access_token !== "string") {
    throw new Error("Browser session endpoint is unavailable. Check the frontend deployment.");
  }
  return result;
}

async function refreshAccess(original, signal) {
  if (tokens !== original) return;
  refresh ??= browserRequest("refresh")
    .then(issued => {
      if (!signal.aborted && tokens === original) tokens = issued;
    })
    .catch(error => {
      if (!signal.aborted && tokens === original && error.status === 401) clearSession();
      throw error;
    })
    .finally(() => { if (!signal.aborted) refresh = null; });
  await refresh;
}

export async function api(path, init = {}) {
  const original = tokens;
  const { signal } = session;
  init = {
    ...init,
    signal: init.signal ? AbortSignal.any([signal, init.signal]) : signal,
  };
  try {
    return await send(path, init, original?.access_token);
  } catch (error) {
    if (signal.aborted || error.status !== 401 || !original || path.startsWith("auth/")) throw error;
    await refreshAccess(original, signal);
    if (signal.aborted || !tokens) throw error;
    return send(path, init, tokens.access_token);
  }
}

export const write = (path, body, method = "POST", headers) =>
  api(path, { method, body: JSON.stringify(body), headers });

async function loadProfile(signal) {
  const user = await api("users/me");
  if (!signal.aborted) store.dispatch(setUser(user));
}

export async function restoreSession() {
  // A password-reset link must reach the public reset form even in a signed-in browser.
  if (new URLSearchParams(window.location.hash.slice(1)).has("token")) return;
  if (!hasSessionHint()) return;
  const { signal } = session;
  try {
    await refreshAccess(tokens, signal);
    if (!signal.aborted && tokens) await loadProfile(signal);
  } catch (error) {
    if (signal.aborted || error.status === 401) {
      if (!signal.aborted) clearSession();
      return;
    }
    throw error;
  }
}

export async function login(email, password) {
  resetMemory();
  const { signal } = session;
  const issued = await browserRequest("login", new URLSearchParams({ username: email, password }));
  if (signal.aborted) return;
  tokens = issued;
  setSessionHint(globalThis.crypto?.randomUUID?.() ?? String(Date.now()));
  await loadProfile(signal);
}

export async function logout() {
  const { signal } = session;
  await refresh?.catch(() => {});
  if (signal.aborted) return;
  await browserRequest("logout");
  if (!signal.aborted) clearSession();
}
