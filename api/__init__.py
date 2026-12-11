"""StockMatrix HTTP API (FastAPI).  The React web app and the Flutter mobile app are both clients of this API.

All business logic stays in the `stockmatrix` package; this layer only adds sign-in, roles, visibility, quotas-per-request and JSON."""
API_PREFIX = "/api/v1"
