import pytest

from stockmatrix import auth


@pytest.mark.parametrize("iss,sub,expected", [
    ("https://accounts.google.com", "1234", "google"),
    ("https://login.microsoftonline.com/t/v2.0", "abc", "microsoft"),
    ("https://x.us.auth0.com/", "facebook|98765", "facebook"),          # Facebook through an Auth0 broker
    ("https://x.us.auth0.com/", "google-oauth2|55", "google"),
    ("https://x.us.auth0.com/", "apple|001", "apple"),
    ("https://x.us.auth0.com/", "github|7", "github"),
    ("https://x.us.auth0.com/", "auth0|u1", "auth0"),
    ("https://sso.mycorp.com/realms/x", "u", "sso.mycorp.com"),
])
def test_provider_detection(iss, sub, expected):
    assert auth.provider_from_claims(iss, sub) == expected


def test_admin_requires_listed_AND_verified_email(monkeypatch):
    monkeypatch.setenv("ADMIN_EMAILS", "boss@co.in, Owner@Co.in")
    ok = auth.make_user("https://accounts.google.com", "1", "Owner@co.in", "Owner", True)
    assert ok["is_admin"] and ok["uid"] == "google:1" and ok["email"] == "owner@co.in"
    assert not auth.make_user("https://accounts.google.com", "2", "boss@co.in", "Boss", False)["is_admin"]   # unverified email
    assert not auth.make_user("https://accounts.google.com", "3", "someone@co.in", "S", True)["is_admin"]    # not listed
    assert not auth.make_user("https://accounts.google.com", "4", None, None, True)["is_admin"]
    assert auth.make_user("https://accounts.google.com", "4", None, None, True)["name"] == "User"


def test_same_person_via_two_providers_gets_two_ids():
    a = auth.make_user("https://accounts.google.com", "1", "a@x.com", "A", True)
    b = auth.make_user("https://x.auth0.com/", "facebook|1", "a@x.com", "A", True)
    assert a["uid"] != b["uid"]          # we do not auto-merge accounts on email (account-takeover risk)


def test_guest_is_not_admin_unless_dev_flag(monkeypatch):
    monkeypatch.delenv("STOCKMATRIX_DEV_ADMIN", raising=False)
    assert auth.guest_user()["is_admin"] is False
    monkeypatch.setenv("STOCKMATRIX_DEV_ADMIN", "1")
    assert auth.guest_user()["is_admin"] is True


class FakeSt:
    def __init__(self, secrets=None, user=None):
        self.secrets, self.user = secrets if secrets is not None else {}, user


class U(dict):
    is_logged_in = True


def test_current_user_modes():
    assert auth.current_user(FakeSt({}))["guest"]                                           # no [auth] -> local guest mode
    cfg = {"auth": {"redirect_uri": "http://x/oauth2callback", "google": {"client_id": "x"}, "auth0": {"client_id": "y"}}}
    assert auth.provider_names(FakeSt(cfg)) == ["google", "auth0"]
    nu = type("NU", (), {"is_logged_in": False})()
    assert auth.current_user(FakeSt(cfg, nu)) is None                                        # not signed in -> show sign-in page
    u = U(iss="https://accounts.google.com", sub="9", email="a@b.com", name="A", email_verified=True)
    got = auth.current_user(FakeSt(cfg, u))
    assert got["uid"] == "google:9" and not got["guest"]


def test_login_options_pair_signup_variants_and_labels():
    from stockmatrix.auth import login_options
    o = login_options(["google", "auth0", "auth0_signup"])
    assert [k for k, _ in o["login"]] == ["google", "auth0"]
    assert [k for k, _ in o["signup"]] == ["google", "auth0_signup"]            # sign-up uses the dedicated section when present
    assert o["login"][0][1] == "Google" and login_options([]) == {"login": [], "signup": []}
