import check_upstox as C
from tests.test_data_layer import CandleSession, client
from stockmatrix.upstox_client import UpstoxClient, RateLimiter
import tempfile


def run(c, sym="TEST"):
    lines = []
    import builtins
    real = builtins.print
    builtins.print = lambda *a, **k: lines.append(" ".join(str(x) for x in a))
    try:
        rc = C.main(sym, client=c)
    finally:
        builtins.print = real
    return rc, "\n".join(lines)


def test_all_green():
    c, _ = client()
    rc, out = run(c)
    assert rc == 0 and out.count("OK") >= 5 and "everything works" in out and "FAIL" not in out


def test_expired_token_is_explained():
    c, _ = client(CandleSession(fail=401))
    rc, out = run(c)
    assert rc >= 1 and "FAIL" in out and "account.upstox.com/developer/apps#analytics" in out


def test_unknown_symbol_and_missing_token(monkeypatch):
    c, _ = client()
    rc, out = run(c, "NOSUCH")
    assert rc >= 1 and "not in the NSE equity list" in out
    monkeypatch.delenv("UPSTOX_ANALYTICS_TOKEN", raising=False)
    monkeypatch.delenv("UPSTOX_ACCESS_TOKEN", raising=False)
    rc, out = run(None)
    assert rc == 1 and "not set in THIS terminal" in out
