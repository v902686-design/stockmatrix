"""Longer quarterly profit history for the post-earnings-drift check, which needs 9 quarters while the main data source returns 4.

Two sources are combined, newest and most trusted first:
  1. our own saved history (grows by one quarter every time a stock's results are fetched; this is the long-term source), and
  2. an optional top-up from a second source (STOCKMATRIX_QUARTER_TOPUP=screener, the default; set it to "off" once the saved
     history is long enough).
A source is only used when its figures match the main source on the quarters they share, so a different basis
(consolidated vs standalone) can never be mixed in.
"""
import os

import pandas as pd

NEEDED = 9


def _end(label):
    try:
        return (pd.to_datetime(str(label), format="%b %Y") + pd.offsets.MonthEnd(0)).normalize()
    except (ValueError, TypeError):
        return None


def contiguous_tail(series):
    """{period label: value} -> (labels, values) of the latest unbroken run of consecutive quarters, oldest first."""
    pts = sorted(((e, k, v) for k, v in series.items() if v is not None and (e := _end(k)) is not None), key=lambda t: t[0])
    run = []
    for e, k, v in reversed(pts):
        if run and (run[-1][0].year * 12 + run[-1][0].month) - (e.year * 12 + e.month) != 3:
            break
        run.append((e, k, v))
    run.reverse()
    return [k for _, k, _ in run], [v for _, _, v in run]


def consistent(base, extra, tol=0.05):
    """True when the two sources agree on at least two shared quarters (within tol, or 1 crore for small numbers)."""
    shared = [k for k in base if k in extra and base[k] is not None and extra[k] is not None]
    if len(shared) < 2:
        return False
    return all(abs(base[k] - extra[k]) <= max(1.0, tol * abs(base[k])) for k in shared)


def merge(base, *extras):
    """Add quarters missing from `base` using each consistent extra source in turn."""
    out = dict(base)
    for ex in extras:
        if ex and consistent(base, ex):
            for k, v in ex.items():
                out.setdefault(k, v)
    return out


def topup_mode():
    return os.environ.get("STOCKMATRIX_QUARTER_TOPUP", "screener").strip().lower()
