"""Request context: who is calling, their role, which features they may see, and the wording they read."""
from dataclasses import dataclass, field

from fastapi import Depends, Header, HTTPException

from stockmatrix import auth, brand, features, roles, service, wording

from . import security


def fail(status, code, message, **extra):
    return HTTPException(status_code=status, detail={"code": code, "message": message, **extra})


@dataclass
class Ctx:
    user: dict                      # uid, provider, email, name, role, is_admin (the REAL role), configured_admin, guest
    role: str                       # the role this request is served as (an admin may preview as Premium/Standard)
    sid: str
    hidden: frozenset = field(default_factory=frozenset)
    consent: bool = True

    @property
    def uid(self):
        return self.user["uid"]

    @property
    def advisory(self):
        return wording.advisory(self.role)

    def vis(self, fid):
        return features.visible(fid, self.hidden)

    def need(self, fid):
        if not self.vis(fid):
            raise fail(403, "feature_hidden", "This part of the app is not available for your account.", feature=fid)

    def words(self, res):
        """Standard users read the neutral wording; Admin and Premium read the advisory wording."""
        return res if self.advisory else wording.neutral(res)


def _bearer(authorization):
    if not authorization or not authorization.lower().startswith("bearer "):
        raise fail(401, "not_signed_in", "Please sign in.")
    return authorization.split(None, 1)[1].strip()


def identity(authorization: str = Header(None)):
    """Cheap dependency: a valid session token -> (claims, user dict with role).  Does not require consent."""
    try:
        c = security.decode(_bearer(authorization))
    except security.AuthError as e:
        raise fail(401, "session_expired", str(e))
    if c.get("guest"):
        user = auth.guest_user()
    else:
        user = auth.make_user(c.get("idp_iss"), c.get("idp_sub"), c.get("email"), c.get("name"), c.get("email_verified"))
    an = service.analytics()
    an.upsert_user(user["uid"], user["provider"], user["email"], user["name"])
    role = roles.effective(user, an.get_role(user["uid"]))
    user = {**user, "role": role, "is_admin": role == roles.ADMIN, "configured_admin": bool(user["is_admin"])}
    return c, user


def me(authorization: str = Header(None), preview: str = Header(None, alias="X-Preview-Role")):
    c, user = identity(authorization)
    an = service.analytics()
    served = preview if (user["is_admin"] and preview in roles.VIEW_ROLES) else user["role"]
    consent = True if user["guest"] else an.has_consent(user["uid"])
    return Ctx(user=user, role=served, sid=c.get("sid") or "", hidden=features.hidden(service.cache(), served), consent=consent)


def member(ctx: Ctx = Depends(me)):
    """Signed in AND accepted the terms (like the consent screen in the old app)."""
    if not ctx.consent:
        raise fail(403, "consent_required", "Please accept the terms to continue.")
    return ctx


def admin(ctx: Ctx = Depends(member)):
    if not ctx.user["is_admin"]:
        raise fail(403, "admin_only", "Admin access is required.")
    return ctx


def nav_for(ctx):
    items = [n for fid, n in (("tab.market", brand.NAV_MARKET), ("tab.research", brand.NAV_RESEARCH), ("tab.sectors", brand.NAV_SECTORS),
                              ("tab.planner", brand.NAV_PLANNER), ("tab.journal", brand.NAV_JOURNAL), ("tab.watch", brand.NAV_WATCH)) if ctx.vis(fid)]
    return items + ([brand.NAV_ADMIN] if ctx.user["is_admin"] else [])
