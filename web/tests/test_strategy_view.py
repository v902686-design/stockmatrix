import json

import pytest

from stockmatrix import strategy_engine as E
from stockmatrix import strategy_view as V
from tests.synth import FakeMD, fund_bundle


@pytest.mark.parametrize("h", list(E.HORIZONS))
def test_chart_spec_is_valid_for_every_horizon(h):
    res = E.run("TEST", h, "Moderate", FakeMD(), fund_bundle())
    spec = V.levels_chart(res).to_dict()                     # altair validates the layered spec against the Vega-Lite schema here
    assert len(spec["layer"]) == 3
    json.dumps(spec)
    rows = V.level_rows(res)
    prices = [r[2] for r in rows]
    assert prices == sorted(prices, reverse=True)            # trim 2 ... exit, strictly top to bottom
    assert [r[0] for r in rows][2] == "Price now" and len(rows) == 7
