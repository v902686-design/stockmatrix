"""Public config, sign-in, the signed-in person's profile, consent, usage and data erasure."""
from fastapi import APIRouter, Body, Depends

from stockmatrix import auth, brand, inbox, roles, service, wording

from .. import deps, security, settings
from ..jsonutil import out

router = APIRouter()
POPULAR = ["NTPC", "TCS", "RELIANCE", "HDFCBANK", "INFY", "ITC"]          # the quick-pick chips on the Stock Research home


@router.get("/health")
def health():
    return out({"ok": True})


@router.get("/config")
def config():
    """Everything a client needs before sign-in."""
    return out({"brand": {"name": brand.NAME, "tagline": brand.TAGLINE, "headline": brand.HEADLINE, "subline": brand.SUBLINE, "url": brand.URL,
                          "support_email": brand.SUPPORT_EMAIL},
                "disclaimer": {"risk": brand.DISCLAIMER_RISK, "edu": brand.DISCLAIMER_EDU, "reg": brand.DISCLAIMER_REG, "full": brand.DISCLAIMER},
                "nav": {"research": brand.NAV_RESEARCH, "market": brand.NAV_MARKET, "watch": brand.NAV_WATCH, "planner": brand.NAV_PLANNER,
                        "sectors": brand.NAV_SECTORS, "admin": brand.NAV_ADMIN},
                "auth": {"google_client_ids": settings.google_client_ids(), "dev": settings.dev_auth_enabled()}})


@router.get("/public/market")
def public_market():
    """The market snapshot for the landing page (no sign-in).  null when the data feed is not available."""
    try:
        return out({"market": service.market_today()})
    except service.AnalysisError:
        return out({"market": None})


@router.post("/auth/google")
def auth_google(body: dict = Body(...)):
    """Exchange a Google ID token for a StockMatrix session token."""
    tok = (body or {}).get("id_token")
    if not tok:
        raise deps.fail(422, "invalid_request", "id_token is required.")
    try:
        c = security.google_verifier(tok)
    except security.AuthError as e:
        raise deps.fail(401, "google_rejected", str(e))
    if not c.get("email_verified") and c.get("email"):
        c = {**c, "email_verified": False}
    user = auth.make_user(c.get("iss"), c.get("sub"), c.get("email"), c.get("name"), c.get("email_verified"))
    user = {**user, "idp_iss": c.get("iss"), "idp_sub": c.get("sub")}
    service.analytics().upsert_user(user["uid"], user["provider"], user["email"], user["name"])
    token = security.issue(user)
    sid = security.decode(token)["sid"]
    service.analytics().log("visit", user["uid"], sid, source=user["provider"])
    return out({"token": token, "token_type": "bearer"})


@router.post("/auth/dev")
def auth_dev():
    """Local development only (API_DEV_AUTH=1): a guest session, admin when STOCKMATRIX_DEV_ADMIN=1."""
    if not settings.dev_auth_enabled():
        raise deps.fail(404, "not_found", "Not found.")
    user = auth.guest_user()
    token = security.issue(user)
    service.analytics().upsert_user(user["uid"], user["provider"], user["email"], user["name"])
    service.analytics().log("visit", user["uid"], security.decode(token)["sid"], source="guest")
    return out({"token": token, "token_type": "bearer"})


def _usage(ctx):
    an, lim = service.analytics(), service.limits()
    if ctx.user["is_admin"]:
        return {"analyses": {"used": an.count_today(ctx.uid, "analysis"), "limit": None}, "ai": {"used": an.count_today(ctx.uid, "ai_summary"), "limit": None}}
    return {"analyses": {"used": an.count_today(ctx.uid, "analysis"), "limit": lim["analyses"]},
            "ai": {"used": an.count_today(ctx.uid, "ai_summary"), "limit": lim["ai"]}}


@router.get("/me")
def profile(ctx: deps.Ctx = Depends(deps.me)):
    u = ctx.user
    return out({"user": {"uid": u["uid"], "name": u["name"], "email": u["email"], "provider": u["provider"], "guest": u["guest"]},
                "role": u["role"], "role_label": roles.LABEL[u["role"]], "is_admin": u["is_admin"], "serving_role": ctx.role,
                "consent": ctx.consent, "advisory": ctx.advisory, "hidden": sorted(ctx.hidden), "nav": deps.nav_for(ctx),
                "usage": _usage(ctx), "watchlist_max": service.analytics().WATCHLIST_MAX,
                "read_guide": list(wording.READ_ADVISORY) if ctx.advisory else None, "popular": POPULAR,
                "inbox_unread": inbox.of(service.cache()).unread() if u["is_admin"] else 0})


@router.post("/me/consent")
def consent(ctx: deps.Ctx = Depends(deps.me)):
    service.analytics().record_consent(ctx.uid)
    return out({"consent": True})


@router.delete("/me")
def erase(ctx: deps.Ctx = Depends(deps.me)):
    """Right to erasure: removes the person and their watchlists; usage events stay as anonymous aggregates."""
    n = service.analytics().delete_user(ctx.uid)
    return out({"deleted": True, "events_anonymised": n})
