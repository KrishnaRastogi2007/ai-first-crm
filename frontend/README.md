# SVR CRM frontend

Run `npm ci` and `npm run dev` from this directory. Start FastAPI separately on port 8000. Vite proxies `/api` to `http://127.0.0.1:8000` during development.

React mounts from `src/main.jsx`. Redux Toolkit in `src/app/store.js` keeps the signed-in user profile. `src/App.jsx` chooses the sign-in screen or the workspace and shows modules available to each role. `src/pages/Workspace.jsx` handles the shared record screens. Account, assistant and voice review have their own components.

`src/app/api.js` uses same-origin `/api/v1` requests, keeps session tokens in memory and refreshes access when needed. FastAPI enforces permissions and record scope. Production hosting must forward `/api/v1` from the frontend origin to FastAPI. The current frontend does not require environment variables.
