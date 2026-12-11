"""Environment-driven settings, read on every call so tests (and a restart-free admin) can change them."""
import os


def _list(name, default=""):
    return [x.strip() for x in os.environ.get(name, default).split(",") if x.strip()]


def google_client_ids():
    """OAuth client IDs whose Google ID tokens we accept: the web client, plus the Android and iOS clients of the mobile app."""
    return _list("GOOGLE_CLIENT_IDS")


def dev_auth_enabled():
    return os.environ.get("API_DEV_AUTH") == "1"


def session_days():
    try:
        return max(1, int(os.environ.get("SESSION_DAYS", 30)))
    except ValueError:
        return 30


def cors_origins():
    return _list("CORS_ORIGINS", "http://localhost:5173,http://localhost:3000")


def capacity():
    """Capacity assumptions for the Admin capacity view (match your hosting plan and data-feed limits)."""
    def i(name, default):
        try:
            return int(os.environ.get(name, default))
        except ValueError:
            return default
    return {"upstox_limit_30min": i("UPSTOX_LIMIT_30MIN", 1000), "ai_daily_budget": i("AI_DAILY_BUDGET", 500),
            "ai_cost_inr": float(os.environ.get("AI_COST_PER_CALL_INR", 0.63)), "capacity_per_day": i("CAPACITY_ANALYSES_PER_DAY", 5000)}
