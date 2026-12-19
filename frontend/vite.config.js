import { defineConfig, loadEnv } from "vite";

const productionPolicy = [
  "default-src 'self'",
  "script-src 'self'",
  "style-src 'self'",
  "img-src 'self' data: https://tile.openstreetmap.org",
  "media-src 'self' blob:",
  "object-src 'none'",
  "base-uri 'none'",
  "form-action 'self'",
].join("; ");

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd());
  const apiBaseUrl = (env.VITE_API_BASE_URL || "").trim();
  let apiOrigin = "";
  if (apiBaseUrl) {
    const url = new URL(apiBaseUrl);
    if (
      !["http:", "https:"].includes(url.protocol) ||
      url.username || url.password || url.search || url.hash ||
      url.pathname !== "/"
    ) {
      throw new Error("VITE_API_BASE_URL must be an HTTP(S) origin without an API path");
    }
    apiOrigin = url.origin;
  }
  const connectSources = apiOrigin ? `'self' ${apiOrigin}` : "'self'";
  const policy = `${productionPolicy}; connect-src ${connectSources}`;
  return {
    plugins: [{
      name: "frontend-content-security-policy",
      apply: "build",
      transformIndexHtml() {
        return [{
          tag: "meta",
          attrs: { "http-equiv": "Content-Security-Policy", content: policy },
          injectTo: "head-prepend",
        }];
      },
    }],
    server: { proxy: {
      "/api/v1/auth/browser": { target: apiOrigin || "http://127.0.0.1:8000", changeOrigin: true },
      "/api": "http://127.0.0.1:8000",
    } },
  };
});
