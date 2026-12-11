"""Trade journal: each user's own trades.  Off for Standard users by default (feature tab.journal); every query is scoped to the caller."""
from typing import Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from stockmatrix import journal, service

from .. import deps
from ..jsonutil import out

router = APIRouter(prefix="/journal")


class NewTrade(BaseModel):
    symbol: str = Field(min_length=1, max_length=30)
    side: str = "long"
    entry: float
    stop: float
    target: Optional[float] = None
    qty: float
    opened: Optional[str] = None
    setup: Optional[str] = Field(default=None, max_length=40)
    thesis: Optional[str] = Field(default=None, max_length=500)


class Edit(BaseModel):
    stop: Optional[float] = None
    target: Optional[float] = None
    setup: Optional[str] = Field(default=None, max_length=40)
    thesis: Optional[str] = Field(default=None, max_length=500)
    exit_note: Optional[str] = Field(default=None, max_length=500)


class Close(BaseModel):
    exit_price: float
    closed: Optional[str] = None
    exit_note: Optional[str] = Field(default=None, max_length=500)


def _payload(ctx):
    rows = service.analytics().journal_list(ctx.uid)
    return {"trades": [journal.enrich(r) for r in rows], "summary": journal.summary(rows)}


def _mine(ctx, tid):
    t = service.analytics().journal_get(ctx.uid, tid)
    if not t:
        raise deps.fail(404, "not_found", "Trade not found.")
    return t


@router.get("")
def trades(ctx: deps.Ctx = Depends(deps.member)):
    ctx.need("tab.journal")
    return out(_payload(ctx))


@router.post("")
def add(body: NewTrade, ctx: deps.Ctx = Depends(deps.member)):
    ctx.need("tab.journal")
    try:
        tid = service.analytics().journal_add(ctx.uid, journal.validate(body.model_dump()))
    except ValueError as e:
        raise deps.fail(422, "invalid_request", str(e))
    return out({"id": tid, **_payload(ctx)}, 201)


@router.patch("/{tid}")
def edit(tid: int, body: Edit, ctx: deps.Ctx = Depends(deps.member)):
    ctx.need("tab.journal")
    t = _mine(ctx, tid)
    f = {k: v for k, v in body.model_dump().items() if v is not None}
    try:
        if "stop" in f or "target" in f:                       # re-check the plan with the new levels
            journal.validate({**t, **f})
    except ValueError as e:
        raise deps.fail(422, "invalid_request", str(e))
    service.analytics().journal_update(ctx.uid, tid, f)
    return out(_payload(ctx))


@router.post("/{tid}/close")
def close(tid: int, body: Close, ctx: deps.Ctx = Depends(deps.member)):
    ctx.need("tab.journal")
    t = _mine(ctx, tid)
    if t["status"] != "open":
        raise deps.fail(422, "invalid_request", "This trade is already closed.")
    try:
        px, day, note = journal.validate_close(body.model_dump(), t)
    except ValueError as e:
        raise deps.fail(422, "invalid_request", str(e))
    service.analytics().journal_close(ctx.uid, tid, px, day, note)
    return out(_payload(ctx))


@router.delete("/{tid}")
def delete(tid: int, ctx: deps.Ctx = Depends(deps.member)):
    ctx.need("tab.journal")
    _mine(ctx, tid)
    service.analytics().journal_delete(ctx.uid, tid)
    return out(_payload(ctx))
