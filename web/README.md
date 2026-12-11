# StockMatrix web (React + TypeScript)

Front end for the StockMatrix API (`../api`). It has the same pages as the Streamlit app: Landing, Market (Overview and Screens), Stock Research with PDF, Trade Planner, Sectors, Watch List and Admin.
Roles (Admin, Premium, Standard), the consent step and the hidden features are all decided by the API; this app only draws what it is given.

## Run (two terminals)

```bash
# 1. API  (from the project root, venv active)
export API_DEV_AUTH=1 STOCKMATRIX_DEV_ADMIN=1      # local only: guest sign-in, guest is admin
uvicorn api.asgi:app --port 8000

# 2. Web
cd web
npm install
npm run dev                                         # http://localhost:5173  (proxies /api to :8000)
```

Sign in with "Continue as guest" while `API_DEV_AUTH=1`.

## Google sign-in (production)
1. Google Cloud Console > APIs & Services > Credentials > Create OAuth client ID > **Web application**.
2. Add your site (https://stockmatrix.in and http://localhost:5173) under *Authorized JavaScript origins*.
3. Give the API the client ID: `GOOGLE_CLIENT_IDS=<id>.apps.googleusercontent.com`, plus `API_SECRET` (32+ random characters), `ADMIN_EMAILS`, `CORS_ORIGINS`. Unset `API_DEV_AUTH`.
The button appears automatically: the API publishes the client ID at `/api/v1/config`.

## Build
```bash
npm run build      # type-check + production bundle in web/dist (static files)
npm test           # unit tests
```
Serve `dist/` from any static host and send `/api/*` to the API (same domain), or set `VITE_API_BASE=https://api.example.com/api/v1` before building.

| Variable | Use |
|---|---|
| `VITE_API_PROXY` | dev proxy target (default http://localhost:8000) |
| `VITE_API_BASE` | API base URL for production builds (default `/api/v1`) |
