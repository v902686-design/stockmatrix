# StockMatrix API

The HTTP API behind the React web app (Round 2) and the Flutter mobile app (Round 3). All analysis logic stays in the `stockmatrix` package;
this layer adds sign-in, roles, per-role visibility, quotas and JSON. The Streamlit app (`app.py`) keeps working side by side until the new clients replace it.

## Run it
```bash
pip install -r requirements.txt
export API_SECRET="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"   # signs session tokens; keep it private and stable
export GOOGLE_CLIENT_IDS="<web client id>.apps.googleusercontent.com"                  # comma-separated; see "Sign-in"
export UPSTOX_ANALYTICS_TOKEN="..."                                                    # same as for the Streamlit app
export ADMIN_EMAILS="you@gmail.com"                                                    # verified Google emails that are Admin
export CORS_ORIGINS="http://localhost:5173,https://stockmatrix.in"                     # where the web app is served from
uvicorn api.asgi:app --host 0.0.0.0 --port 8000
```
Interactive docs: `http://localhost:8000/docs` · schema: `/openapi.json` (a copy is in `docs/openapi.json` for code generation).
The scheduled scans (sector index, GARP, market scan) start with the API; set `SCHEDULER=0` on a second instance.

Local development without Google: `API_DEV_AUTH=1` turns on `POST /api/v1/auth/dev`, which returns a guest session (an Admin one with
`STOCKMATRIX_DEV_ADMIN=1`). Never set it on a public server.

The API and the Streamlit app share the same databases (`CACHE_DB_PATH`, `ANALYTICS_DB_PATH`), so users, roles, watchlists and visibility switches carry over.

## Sign-in (the same for web and mobile)
1. The client signs the person in with Google and receives a **Google ID token**.
2. `POST /api/v1/auth/google {"id_token": "..."}` verifies it (signature, audience, issuer, expiry) and returns `{"token": "<session token>"}`.
3. Send `Authorization: Bearer <session token>` on every other call. Sessions last `SESSION_DAYS` (30). Roles are read on every request, so a role change applies at once.
4. First sign-in: `GET /me` shows `consent: false`; data routes answer **403 `consent_required`** until the client calls `POST /me/consent`.

`GOOGLE_CLIENT_IDS` must list every client ID the ID token can be issued for. Web uses the *Web application* client. The Flutter app should
request the token with `serverClientId` set to that same Web client ID, so one ID covers both (add the Android/iOS client IDs too if you prefer separate audiences).
Facebook/Apple/GitHub logins are not in this round (they need a broker such as Auth0); the token exchange is the only place to add them.

## Conventions
- Base path `/api/v1`. JSON everywhere (NaN/inf become `null`). Dates are ISO strings.
- Errors: `{"error": {"code": "...", "message": "..."}}` with the status below.

| Status | `code` | Meaning |
|---|---|---|
| 401 | `not_signed_in`, `session_expired`, `google_rejected` | send the person back to sign-in |
| 403 | `consent_required` | show the terms screen, then `POST /me/consent` |
| 403 | `feature_hidden` (+ `feature`) | this component is switched off for the caller's role |
| 403 | `admin_only` | Admin role needed |
| 404 | `not_found` | unknown list/job/screen/watchlist (or someone else's) |
| 409 | `list_full`, `last_list`, `own_role`, `locked` | conflict with a rule |
| 422 | `analysis_error`, `invalid_request` | bad symbol, data not ready yet, invalid input (message is user-presentable) |
| 429 | `quota_exceeded` | daily analysis or AI allowance used up (resets at midnight IST) |

- **Roles and wording.** Admin and Premium read the advisory wording; Standard reads the neutral wording (the API rewrites the sentences, the numbers are the same).
  `GET /me` returns `hidden` (feature ids switched off for the caller), `nav` (tabs to show) and `usage`. Clients should hide what is in `hidden`; the API also
  refuses the hidden tabs, screens, planner, AI and PDF, and leaves hidden market sections and watchlist columns out of responses.
- An Admin can send `X-Preview-Role: premium|standard` to see the app as that role.
- Vendor names never appear in responses.

## Endpoints
| Area | Calls |
|---|---|
| Public | `GET /health` · `GET /config` (brand, disclaimer, nav names, Google client ids) · `GET /public/market` (landing page snapshot) |
| Account | `POST /auth/google` · `POST /auth/dev` (dev only) · `GET /me` · `POST /me/consent` · `DELETE /me` (erase account) |
| Market | `GET /market?refresh=` · `GET /screens` (grouped, with counts and scan time) · `GET /screens/{golden_cross\|momentum\|reclaim\|reversal\|garp}` |
| Research | `GET /search?q=` · `GET /symbols` · `GET /stocks/{symbol}?exchange=&basis=&avg_price=&ai=&refresh=` (result + facts/kpis/plan + chart + watched) · `GET /stocks/{symbol}/chart?range=1M\|3M\|6M\|1Y` · `GET /stocks/{symbol}/quarterly?basis=` · `GET /stocks/{symbol}/report.pdf` |
| Trade Planner | `GET /planner/options` · `POST /planner {symbol, horizon, risk, ai, sip_amount, refresh}` |
| Sectors | `GET /sectors` · `GET /sectors/industries?path=` · `GET /sectors/companies?path=` (path is `Sector` or `Sector\|\|Industry`) |
| Watch List | `GET/POST /watchlists` · `PATCH/DELETE /watchlists/{id}` · `GET/POST /watchlists/{id}/stocks` · `DELETE /watchlists/{id}/stocks/{symbol}` · `PUT /watchlists/star/{symbol}` |
| Admin | `GET /admin/overview\|stocks\|people\|traffic\|capacity\|system` · `GET /admin/users` · `PUT /admin/users/{uid}/role` · `GET/PUT /admin/features` · `POST /admin/features/show-all\|restore-defaults` · `GET /admin/jobs` · `PUT /admin/jobs/{id}` · `POST /admin/jobs/{id}/run` · `GET /admin/export/events.csv\|users.csv` · `POST /admin/purge` |

## Tests
`python -m pytest tests/test_api.py` runs the whole API offline (data is stubbed; sign-in uses a fake Google verifier).

## Not in this round
No rate limiting beyond the per-user daily quotas (put the API behind your host's rate limiter), no token revocation (sessions are stateless; erasing an account does not
end an existing token, the next call simply recreates an empty user), and the Streamlit-only UI helpers (`ui.py`, `landing.py`, `strategy_view.py`) are not used by the API.
