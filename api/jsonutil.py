"""JSON that never fails on what the analysis code returns: NaN/inf -> null, numpy and pandas values, dates, tuples."""
import json
import math
from datetime import date, datetime

from starlette.responses import JSONResponse


def clean(o):
    if o is None or isinstance(o, (str, bool, int)):
        return o
    if isinstance(o, float):
        return o if math.isfinite(o) else None
    if isinstance(o, (date, datetime)):
        return o.isoformat()
    if isinstance(o, dict):
        return {str(k): clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple, set, frozenset)):
        return [clean(v) for v in o]
    if hasattr(o, "to_dict") and hasattr(o, "columns"):           # pandas DataFrame
        return clean(o.to_dict("records"))
    if hasattr(o, "tolist"):                                      # numpy array, pandas Series
        return clean(o.tolist())
    if hasattr(o, "item"):                                        # numpy scalar
        return clean(o.item())
    return str(o)


class CleanJSON(JSONResponse):
    def render(self, content) -> bytes:
        return json.dumps(clean(content), ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()


def out(payload, status=200):
    return CleanJSON(payload, status_code=status)
