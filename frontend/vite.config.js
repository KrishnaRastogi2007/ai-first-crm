import { defineConfig } from "vite";

const productionPolicy = [
  "default-src 'self'",
  "script-src 'self'",
  "style-src 'self'",
  "img-src 'self' data:",
  "media-src 'self' blob:",
  "object-src 'none'",
  "base-uri 'none'",
  "form-action 'self'",
].join("; ");

export default defineConfig({
  plugins: [{
    name: "frontend-content-security-policy",
    apply: "build",
    transformIndexHtml() {
      return [{
        tag: "meta",
        attrs: { "http-equiv": "Content-Security-Policy", content: productionPolicy },
        injectTo: "head-prepend",
      }];
    },
  }],
  server: { proxy: { "/api": "http://127.0.0.1:8000" } },
});
