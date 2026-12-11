from stockmatrix import fund_score, peerbench as pb

IDX = {"sectors": {"FMCG": [
    {"symbol": "HINDUNILVR", "industry": "Personal Products", "pe": 51.2, "mcap": 500000},
    {"symbol": "NESTLEIND", "industry": "Personal Products", "pe": 68.0, "mcap": 230000},
    {"symbol": "BRITANNIA", "industry": "Personal Products", "pe": 55.0, "mcap": 130000},
    {"symbol": "DABUR", "industry": "Personal Products", "pe": 48.0, "mcap": 90000},
    {"symbol": "COLGATE", "industry": "Personal Products", "pe": 47.0, "mcap": 75000},
    {"symbol": "MARICO", "industry": "Personal Products", "pe": 52.0, "mcap": 70000},
    {"symbol": "ITC", "industry": "Cigarettes", "pe": 24.0, "mcap": 550000},
    {"symbol": "GODFRYPHLP", "industry": "Cigarettes", "pe": 26.0, "mcap": 20000},
    {"symbol": "TINY", "industry": "Personal Products", "pe": 900.0, "mcap": 100},
]}}


def test_benchmark_is_the_median_of_the_industry_peers_without_the_stock_itself():
    b = pb.benchmark(IDX, "HINDUNILVR")
    assert b["basis"] == "industry" and b["n"] == 5 and b["pe"] == 52.0                  # 47, 48, 52, 55, 68 -> 52; ITC and the 900x outlier excluded
    assert "HINDUNILVR" not in [p["symbol"] for p in b["peers"]]


def test_thin_industry_falls_back_to_the_sector_and_none_without_peers():
    b = pb.benchmark(IDX, "ITC")                                                        # only one other cigarette company
    assert b["basis"] == "sector" and b["n"] == 7                                        # every other FMCG name, the 900x outlier excluded
    assert pb.benchmark({"sectors": {}}, "X") is None and pb.benchmark(None, "X") is None


def test_apply_replaces_the_broad_sector_pe_and_says_so(monkeypatch):
    pb.install(lambda: IDX)
    try:
        D = {"sector": "FMCG", "cls_text": "FMCG", "sector_ratios": {"P/E": {"company": 51.2, "sector": 28.2}}}
        out = pb.apply(D, "HINDUNILVR")
        assert out["sector_ratios"]["P/E"] == {"company": 51.2, "sector": 52.0, "upstox_sector": 28.2}
        assert D["sector_ratios"]["P/E"]["sector"] == 28.2                              # the input is not changed in place
    finally:
        pb.install(lambda: None)
    assert pb.apply(D, "HINDUNILVR") is D                                               # no index: Upstox's figure stays
