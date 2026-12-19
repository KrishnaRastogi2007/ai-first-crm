# SVR CRM frontend

Run `npm ci` and `npm run dev` from this directory. Start FastAPI separately on port 8000. Vite proxies `/api` to `http://127.0.0.1:8000` during development.

React mounts from `src/main.jsx`. Redux Toolkit in `src/app/store.js` keeps the signed-in user profile. `src/App.jsx` chooses the sign-in screen or the workspace and shows modules available to each role. `src/pages/Workspace.jsx` handles the shared record screens. Account, assistant and voice review have their own components.

`src/app/api.js` keeps access tokens in memory and restores each tab's session through a rotating, path-scoped HttpOnly refresh cookie. Only the tab session identifier and navigation preference are stored in session storage. Separate logins in the same browser can use different accounts independently. FastAPI enforces permissions and record scope. The browser-specific authentication routes preserve the existing API token contracts for other clients.

On Cloudflare Pages, set `VITE_API_BASE_URL` in the production environment variables (available at build time and runtime) to the Render HTTPS origin, without `/api/v1`, and deploy through Git. The build copies `public/_worker.js` and `_routes.json` to `dist` to forward only browser session endpoints to Render. Other API calls use the configured backend origin. On Render, set `CORS_ALLOWED_ORIGINS` to a JSON array containing the exact Cloudflare frontend origin, with no trailing slash. Deploy the backend browser endpoints before the frontend. Leave `VITE_API_BASE_URL` unset for local Vite proxying.
