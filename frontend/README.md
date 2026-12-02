# SVR CRM frontend

Run `npm ci` and `npm run dev` from this directory. Start FastAPI separately on port 8000. Vite proxies `/api` to `http://127.0.0.1:8000` during development.

React mounts from `src/main.jsx`. Redux Toolkit in `src/app/store.js` keeps the signed-in user profile. `src/App.jsx` chooses the sign-in screen or the workspace and shows modules available to each role. `src/pages/Workspace.jsx` handles the shared record screens. Account, assistant and voice review have their own components.

`src/app/api.js` keeps session tokens in memory and refreshes access when needed. FastAPI enforces permissions and record scope.

On Cloudflare Pages, set `VITE_API_BASE_URL` in the production build environment to the Render HTTPS origin, without `/api/v1`, and redeploy. The build adds that origin to the browser's Content Security Policy. On Render, set `CORS_ALLOWED_ORIGINS` to a JSON array containing the exact Cloudflare frontend origin, with no trailing slash. Leave `VITE_API_BASE_URL` unset for local Vite proxying or a production setup that already forwards same-origin `/api/v1` requests.
