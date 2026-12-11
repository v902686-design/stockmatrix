"""Admin console: usage analytics, users and roles, component visibility, scheduled jobs and data export.  Every route needs the Admin role."""
import os
import time

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from pydantic import BaseModel

from stockmatrix import auth, features, inbox, jobs, notify, roles, service, sourcehealth
from stockmatrix.analytics import period

from .. import deps, settings
from ..jsonutil import out

router = APIRouter(prefix="/admin")

GRAN = ("hour", "day", "week", "month")


def _an():
    return service.analytics()


@router.get("/overview")
def overview(days: int = Query(7, ge=1, le=365), gran: str = Query("day"), ctx: deps.Ctx = Depends(deps.admin)):
    gran = gran if gran in GRAN else "day"
    start, end = period(days)
    a = _an()
    return out({"kpis": a.kpis(start, end), "analyses": a.volume(start, end, gran), "visits": a.volume(start, end, gran, "visit"), "granularity": gran})


@router.get("/stocks")
def stocks(days: int = Query(7, ge=1, le=365), ctx: deps.Ctx = Depends(deps.admin)):
    start, end = period(days)
    a = _an()
    return out({"top": a.top_stocks(start, end, 25), "trending": a.trending_stocks(max(1, min(days, 30))), "verdicts": a.verdict_mix(start, end),
                "sources": a.source_mix(start, end), "horizons": a.horizon_mix(start, end)})


@router.get("/people")
def people(days: int = Query(30, ge=1, le=365), gran: str = Query("day"), ctx: deps.Ctx = Depends(deps.admin)):
    gran = gran if gran in GRAN else "day"
    start, end = period(days)
    a = _an()
    top = a.top_users(start, end, 20)
    return out({"signups": a.signups(start, end, gran), "providers": a.provider_mix(), "new_vs_returning": a.new_vs_returning(start, end, gran),
                "top_users": top.drop(columns=["last_ts"], errors="ignore"), "retention": a.retention()})


@router.get("/traffic")
def traffic(days: int = Query(30, ge=1, le=365), ctx: deps.Ctx = Depends(deps.admin)):
    start, end = period(days)
    return out({"heatmap": _an().heatmap(start, end)})


@router.get("/capacity")
def capacity(days: int = Query(30, ge=7, le=365), ctx: deps.Ctx = Depends(deps.admin)):
    s = settings.capacity()
    start, end = period(days)
    cap = _an().capacity(start, end, s["upstox_limit_30min"], s["ai_daily_budget"], s["ai_cost_inr"], s["capacity_per_day"])
    return out({"capacity": cap, "assumptions": s})


# ---------------------------------------------------------------------------- users and roles
@router.get("/users")
def users(q: str = "", role: str | None = None, limit: int = Query(25, ge=1, le=200), offset: int = Query(0, ge=0), ctx: deps.Ctx = Depends(deps.admin)):
    a = _an()
    df, total = a.list_users(q, role if role in roles.ROLES else None, limit=limit, offset=offset)
    locked = auth.admin_emails()
    rows = [{**r, "locked": roles.locked(r.get("email"), locked)} for r in df.to_dict("records")]
    return out({"users": rows, "total": total, "counts": a.role_counts(), "recent_changes": a.role_changes(8)})


class RoleBody(BaseModel):
    role: str


@router.put("/users/{uid}/role")
def set_role(uid: str, body: RoleBody, ctx: deps.Ctx = Depends(deps.admin)):
    if body.role not in roles.ROLES:
        raise deps.fail(422, "invalid_request", "Role must be admin, premium or standard.")
    if uid == ctx.uid and body.role != roles.ADMIN:
        raise deps.fail(409, "own_role", "You cannot remove your own Admin role. Ask another admin.")
    a = _an()
    row = a.q("SELECT email FROM users WHERE uid=?", (uid,))
    if row.empty:
        raise deps.fail(404, "not_found", "User not found.")
    if roles.locked(row.iloc[0]["email"], auth.admin_emails()):
        raise deps.fail(409, "locked", "This admin is set in the server settings and cannot be changed here.")
    a.set_role(uid, None if body.role == roles.STANDARD else body.role, by=ctx.uid)
    return out({"uid": uid, "role": body.role})


# ---------------------------------------------------------------------------- visibility
@router.get("/features")
def feature_list(ctx: deps.Ctx = Depends(deps.admin)):
    c = service.cache()
    hid = {r: features.hidden(c, r) for r in features.ROLES}
    return out({"groups": features.GROUPS, "roles": list(features.ROLES),
                "features": [{"id": f.id, "group": f.group, "title": f.title, "about": f.about, "visible": {r: f.id not in hid[r] for r in features.ROLES}}
                             for f in features.REGISTRY]})


class VisibleBody(BaseModel):
    id: str
    role: str
    visible: bool


@router.put("/features")
def feature_set(body: VisibleBody, ctx: deps.Ctx = Depends(deps.admin)):
    if body.id not in features.BY_ID or body.role not in features.ROLES:
        raise deps.fail(422, "invalid_request", "Unknown component or role.")
    features.set_visible(service.cache(), body.id, body.role, body.visible)
    return out({"id": body.id, "role": body.role, "visible": body.visible})


@router.post("/features/show-all")
def feature_show_all(role: str | None = None, ctx: deps.Ctx = Depends(deps.admin)):
    features.show_all(service.cache(), role if role in features.ROLES else None)
    return out({"ok": True})


@router.post("/features/restore-defaults")
def feature_defaults(ctx: deps.Ctx = Depends(deps.admin)):
    features.restore_defaults(service.cache())
    return out({"ok": True})


# ---------------------------------------------------------------------------- scheduled jobs
@router.get("/jobs")
def job_list(ctx: deps.Ctx = Depends(deps.admin)):
    c = service.cache()
    sts = jobs.status(c)
    for s in sts:
        s["log"] = jobs.log_lines(c, s["id"])[-40:]
    return out({"jobs": sts, "scheduler_alive": jobs.scheduler_alive(c), "now": time.time()})


class OnBody(BaseModel):
    enabled: bool


def _job(job_id):
    if job_id not in {j.id for j in jobs.JOBS}:
        raise deps.fail(404, "not_found", "Unknown job.")


@router.put("/jobs/{job_id}")
def job_switch(job_id: str, body: OnBody, ctx: deps.Ctx = Depends(deps.admin)):
    _job(job_id)
    jobs.set_enabled(service.cache(), job_id, body.enabled)
    return out({"id": job_id, "enabled": body.enabled})


@router.post("/jobs/{job_id}/run")
def job_run(job_id: str, ctx: deps.Ctx = Depends(deps.admin)):
    _job(job_id)
    started = bool(jobs.run_now(service.cache(), job_id, "manual"))
    return out({"id": job_id, "started": started}, 202 if started else 200)


@router.post("/jobs/{job_id}/stop")
def job_stop(job_id: str, ctx: deps.Ctx = Depends(deps.admin)):
    """Stop a running (or stuck) job: clears its running state at once; a live job ends itself within a moment."""
    _job(job_id)
    return out({"id": job_id, "stopped": jobs.stop(service.cache(), job_id)})


# ---------------------------------------------------------------------------- data-source health and alerts
@router.get("/sources")
def sources(ctx: deps.Ctx = Depends(deps.admin)):
    """Each outside data source: working or failing, recent failures by kind, the last daily check, and where alerts are sent."""
    service.cache()
    return out({"sources": sourcehealth.status(), "alerts": notify.describe(), "now": time.time()})


class _FlowSyms(BaseModel):
    symbols: list[str]


@router.get("/orderflow/symbols")
def flow_symbols(ctx: deps.Ctx = Depends(deps.admin)):
    """Stocks the live order-flow recorder captures every session (plus STOCKMATRIX_FLOW_SYMBOLS and users' requests for today)."""
    from stockmatrix import flowstore
    c = service.cache()
    return out({"symbols": c.get("flow:symbols") or [], "today": flowstore.wanted(c), "max": int(os.environ.get("STOCKMATRIX_FLOW_MAX", 50)),
                "recorder_in_api": os.environ.get("STOCKMATRIX_FLOW_RECORDER") == "1"})


@router.put("/orderflow/symbols")
def flow_symbols_set(body: _FlowSyms, ctx: deps.Ctx = Depends(deps.admin)):
    def ok(s):
        try:
            return service.clean_symbol(s)
        except service.AnalysisError:
            return None                                       # a mistyped entry is skipped, not a reason to reject the list
    syms = [x for x in dict.fromkeys(ok(s) for s in body.symbols) if x][: int(os.environ.get("STOCKMATRIX_FLOW_MAX", 50))]
    service.cache().set("flow:symbols", syms, 3650 * 86400)
    return out({"symbols": syms})


@router.post("/sources/check")
def sources_check(ctx: deps.Ctx = Depends(deps.admin)):
    """Run the data source check now (the same job as the daily one)."""
    started = bool(jobs.run_now(service.cache(), "source_check", "manual"))
    return out({"started": started}, 202 if started else 200)


@router.post("/sources/test-alert")
def sources_test_alert(ctx: deps.Ctx = Depends(deps.admin)):
    """Send a test message to every configured channel and say which ones worked."""
    if not notify.channels():
        return out({"results": {}, "message": "No alert channel is set up. Add ALERT_EMAIL_TO + ALERT_SMTP_*, ALERT_TELEGRAM_*, or ALERT_WEBHOOK_URL to the server's environment."})
    res = notify.send("Test alert", "If you can read this, StockMatrix data-source alerts reach you.", sync=True)
    return out({"results": res, "message": ", ".join(f"{k}: {v}" for k, v in res.items())})


# ---------------------------------------------------------------------------- export and retention
@router.get("/export/events.csv")
def export_events(days: int = Query(30, ge=1, le=3650), ctx: deps.Ctx = Depends(deps.admin)):
    start, end = period(days)
    return Response(_an().export_events(start, end).to_csv(index=False), media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="events.csv"'})


@router.get("/export/users.csv")
def export_users(ctx: deps.Ctx = Depends(deps.admin)):
    return Response(_an().export_users().to_csv(index=False), media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="users.csv"'})


@router.post("/purge")
def purge(days: int = Query(395, ge=30), ctx: deps.Ctx = Depends(deps.admin)):
    return out({"deleted": _an().purge_events_older_than(days)})


@router.get("/system")
def system(ctx: deps.Ctx = Depends(deps.admin)):
    from stockmatrix import provider
    return out({"cache": service.cache().stats(), "provider": provider.stats, "last_sector_error": service.LAST_SECTOR_ERROR.get("msg")})


class CacheBody(BaseModel):
    enabled: bool


@router.put("/cache")
def cache_switch(body: CacheBody, ctx: deps.Ctx = Depends(deps.admin)):
    service.cache().set_enabled(body.enabled)
    return out(service.cache().stats())


@router.post("/cache/clear")
def cache_clear(ctx: deps.Ctx = Depends(deps.admin)):
    n = service.cache().clear_data()
    return out({"cleared": n, **service.cache().stats()})


# ---------------------------------------------------------------------------- inbox (error tickets)
def _inbox():
    return inbox.of(service.cache())


@router.get("/inbox")
def inbox_list(status: str = "open", source: str | None = None, q: str = "", limit: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0), ctx: deps.Ctx = Depends(deps.admin)):
    rows, total = _inbox().list(status if status in inbox.STATUSES else "all", source, q, limit, offset)
    return out({"tickets": rows, "total": total, "counts": _inbox().counts()})


@router.get("/inbox/{tid}")
def inbox_get(tid: int, ctx: deps.Ctx = Depends(deps.admin)):
    t = _inbox().get(tid)
    if t is None:
        raise deps.fail(404, "not_found", "Ticket not found.")
    return out({"ticket": t, "counts": _inbox().counts()})


class TicketStatus(BaseModel):
    status: str


@router.put("/inbox/{tid}/status")
def inbox_status(tid: int, body: TicketStatus, ctx: deps.Ctx = Depends(deps.admin)):
    if body.status not in inbox.STATUSES:
        raise deps.fail(422, "invalid_request", "Status must be open or resolved.")
    if not _inbox().set_status(tid, body.status):
        raise deps.fail(404, "not_found", "Ticket not found.")
    return out({"id": tid, "status": body.status, "counts": _inbox().counts()})


@router.post("/inbox/read-all")
def inbox_read_all(ctx: deps.Ctx = Depends(deps.admin)):
    _inbox().mark_all_read()
    return out({"counts": _inbox().counts()})


@router.post("/inbox/clear-resolved")
def inbox_clear(ctx: deps.Ctx = Depends(deps.admin)):
    n = _inbox().clear_resolved()
    return out({"deleted": n, "counts": _inbox().counts()})


@router.delete("/inbox/{tid}")
def inbox_delete(tid: int, ctx: deps.Ctx = Depends(deps.admin)):
    if not _inbox().delete(tid):
        raise deps.fail(404, "not_found", "Ticket not found.")
    return out({"id": tid, "counts": _inbox().counts()})
