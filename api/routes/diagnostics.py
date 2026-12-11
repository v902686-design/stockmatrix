"""Errors reported by the web app's browser console.  They land in the admin inbox as tickets."""
from fastapi import APIRouter, Header
from pydantic import BaseModel, Field

from stockmatrix import inbox, service

from ..jsonutil import out

router = APIRouter()


class ClientError(BaseModel):
    kind: str = Field("error", max_length=20)                 # error | rejection | console | render
    message: str = Field(..., max_length=500)
    stack: str = Field("", max_length=4000)
    page: str = Field("", max_length=200)


@router.post("/client-errors", status_code=202)
def client_error(body: ClientError, user_agent: str = Header("")):
    """Open to visitors who are not signed in too (a sign-in page can break). Size limits above, and the inbox rate-limits and de-duplicates."""
    where = inbox.clean(body.page.split("#")[0], 120) or "browser"
    detail = f"{body.kind}\n{body.stack}\n\nBrowser: {user_agent[:120]}"
    inbox.report(service.cache(), "browser", f"{body.message}", detail, where)
    return out({"ok": True}, 202)
