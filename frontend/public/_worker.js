const sessionPaths = new Set([
  "/api/v1/auth/browser/login",
  "/api/v1/auth/browser/refresh",
  "/api/v1/auth/browser/logout",
]);

function error(message, status) {
  return Response.json({ error: { message } }, { status, headers: { "Cache-Control": "no-store" } });
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (!sessionPaths.has(url.pathname)) return env.ASSETS.fetch(request);
    if (request.method !== "POST") return error("Method not allowed", 405);
    if (request.headers.get("Origin") !== url.origin || request.headers.get("X-CRM-Session") !== "1") {
      return error("Invalid browser session request", 403);
    }
    let upstream;
    try {
      upstream = new URL(env.VITE_API_BASE_URL);
      if (upstream.protocol !== "https:" || upstream.username || upstream.password ||
          upstream.pathname !== "/" || upstream.search || upstream.hash || upstream.origin === url.origin) {
        throw new Error("Invalid backend origin");
      }
    } catch {
      return error("Browser session backend is not configured", 503);
    }
    const headers = new Headers();
    for (const key of ["content-type", "cookie", "origin", "user-agent", "sec-ch-ua", "x-crm-session"]) {
      const value = request.headers.get(key);
      if (value) headers.set(key, value);
    }
    try {
      const response = await fetch(new URL(url.pathname, upstream), {
        method: "POST", headers, body: request.body, redirect: "manual",
      });
      // Preserve the host-only Set-Cookie header so the browser stores it on Pages.
      if (response.status >= 300 && response.status < 400) return error("Backend temporarily unavailable", 503);
      const outgoing = new Headers(response.headers);
      outgoing.set("Cache-Control", "no-store");
      return new Response(response.body, { status: response.status, headers: outgoing });
    } catch {
      return error("Backend temporarily unavailable. Please retry.", 503);
    }
  },
};
