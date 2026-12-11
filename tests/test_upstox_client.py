

def test_token_pasted_with_curly_quotes_is_cleaned_and_junk_is_rejected():
    import pytest
    from stockmatrix import upstox_client as U
    assert U.clean_token("“abc.def” ") == "abc.def" and U.clean_token("Bearer 'abc'") == "abc"
    assert U.UpstoxClient(token="“abc”").token == "abc"
    with pytest.raises(U.UpstoxError, match="stray characters"):
        U.UpstoxClient(token="abc“def")
