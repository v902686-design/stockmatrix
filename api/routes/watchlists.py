"""Per-user watchlists (up to 5 lists of 25 stocks) with the shared end-of-day snapshot of each stock."""
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from stockmatrix import rsrank, service

from .. import deps
from ..jsonutil import out

router = APIRouter(prefix="/watchlists")

# snapshot fields shown only when their component is visible to the caller's role
FIELD_FEATURE = {"price": "watch.price", "low52": "watch.price", "high52": "watch.price", "fund_pct": "watch.fundamental", "fund_label": "watch.fundamental",
                 "tech_pct": "watch.technical", "tech_label": "watch.technical", "action": "watch.call"}


class NameBody(BaseModel):
    name: str = Field(min_length=1, max_length=60)


class SymbolBody(BaseModel):
    symbol: str = Field(min_length=1, max_length=60)


def _lists(ctx):
    return service.analytics().wl_lists(ctx.uid)


def _need_list(ctx, list_id):
    if list_id not in [l["id"] for l in _lists(ctx)]:
        raise deps.fail(404, "not_found", "Watchlist not found.")


def _value_error(e):
    return deps.fail(422, "invalid_request", str(e))


@router.get("")
def lists(ctx: deps.Ctx = Depends(deps.member)):
    ctx.need("tab.watch")
    return out({"lists": _lists(ctx), "stocks_max": service.analytics().WATCHLIST_MAX, "lists_max": service.analytics().LISTS_MAX})


@router.post("")
def create(body: NameBody, ctx: deps.Ctx = Depends(deps.member)):
    ctx.need("watch.manage")
    try:
        lid = service.analytics().wl_create(ctx.uid, body.name)
    except ValueError as e:
        raise _value_error(e)
    return out({"id": lid, "lists": _lists(ctx)}, 201)


@router.patch("/{list_id}")
def rename(list_id: int, body: NameBody, ctx: deps.Ctx = Depends(deps.member)):
    ctx.need("watch.manage")
    _need_list(ctx, list_id)
    try:
        service.analytics().wl_rename(ctx.uid, list_id, body.name)
    except ValueError as e:
        raise _value_error(e)
    return out({"lists": _lists(ctx)})


@router.delete("/{list_id}")
def delete(list_id: int, ctx: deps.Ctx = Depends(deps.member)):
    ctx.need("watch.manage")
    _need_list(ctx, list_id)
    if not service.analytics().wl_delete_list(ctx.uid, list_id):
        raise deps.fail(409, "last_list", "You need at least one watchlist.")
    return out({"lists": _lists(ctx)})


@router.get("/{list_id}/stocks")
def stocks(list_id: int, refresh: bool = False, ctx: deps.Ctx = Depends(deps.member)):
    """Stocks in one list with their snapshot.  Stale snapshots are refreshed first (at most 8 per request); `refresh` forces it."""
    ctx.need("tab.watch")
    _need_list(ctx, list_id)
    an = service.analytics()
    rows = an.wl_list(ctx.uid, list_id)
    syms = [r["symbol"] for r in rows]
    stale = [s for s in syms if refresh or service.snapshot_is_stale(an.snap_get([s]).get(s))]
    if stale:
        service.refresh_snapshots(stale, force=refresh, only_stale=not refresh, limit=8)
    snaps = an.snap_get(syms)
    items = []
    for r in rows:
        sn = snaps.get(r["symbol"])
        snap = None if not sn else {k: v for k, v in sn.items() if FIELD_FEATURE.get(k) is None or ctx.vis(FIELD_FEATURE[k])}
        if snap and "action" in snap and snap["action"]:
            snap = {**snap, "action": ctx.words(snap["action"])}
        rs = (rsrank.lookup(service.cache(), r["symbol"]) or {}).get("rating") if ctx.vis("watch.technical") else None
        items.append({"symbol": r["symbol"], "added": r["added"], "snapshot": snap, "rs": rs})
    ts = [v["updated"] for v in snaps.values() if v.get("updated")]
    return out({"stocks": items, "updated": min(ts) if ts else None})


@router.post("/{list_id}/stocks")
def add(list_id: int, body: SymbolBody, ctx: deps.Ctx = Depends(deps.member)):
    ctx.need("watch.add")
    _need_list(ctx, list_id)
    sym = service.clean_symbol(body.symbol)
    if not service.analytics().wl_add(ctx.uid, sym, list_id):
        raise deps.fail(409, "list_full", f"A watchlist can hold {service.analytics().WATCHLIST_MAX} stocks. Remove one first.")
    service.refresh_snapshots([sym], only_stale=True, limit=1)
    return out({"symbol": sym}, 201)


@router.delete("/{list_id}/stocks/{symbol}")
def remove(list_id: int, symbol: str, ctx: deps.Ctx = Depends(deps.member)):
    _need_list(ctx, list_id)
    service.analytics().wl_remove(ctx.uid, service.clean_symbol(symbol), list_id)
    return out({"removed": symbol.upper()})


@router.put("/star/{symbol}")
def star(symbol: str, list_id: int | None = None, ctx: deps.Ctx = Depends(deps.member)):
    """The star on a stock page: add the stock to the first list, or remove it from all lists when it is already watched."""
    ctx.need("research.watch")
    sym = service.clean_symbol(symbol)
    an = service.analytics()
    if an.wl_has(ctx.uid, sym):
        an.wl_remove(ctx.uid, sym)
        return out({"watched": False})
    if not an.wl_add(ctx.uid, sym, list_id):
        raise deps.fail(409, "list_full", "Your watchlist is full.")
    return out({"watched": True})
