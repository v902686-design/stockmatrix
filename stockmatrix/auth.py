"""Sign-in with Google / Microsoft / Facebook / Apple / GitHub ... through Streamlit's built-in OpenID Connect login.

Streamlit's st.login() speaks OIDC only.  Google and Microsoft are OIDC providers, so they connect directly.
Facebook, Apple, GitHub, LinkedIn etc. are not plain OIDC for a web app, so they connect through a broker such as Auth0
(or Keycloak / Okta / Firebase): add ONE [auth.auth0] provider and enable the social connections in the broker's dashboard.
See secrets.toml.example.

This module never stores passwords and never sees them; the provider authenticates the person and hands back an ID token.

current_user() returns:  {uid, provider, email, name, email_verified, is_admin, guest}  or None when not signed in.
"""
import os

# Provider buttons shown on the sign-in page: secrets.toml section name -> label
LABELS = {"google": "Google", "microsoft": "Microsoft", "auth0": "Facebook, Apple, GitHub & more", "okta": "Okta",
          "keycloak": "Keycloak", "facebook": "Facebook"}


def admin_emails():
    return {e.strip().lower() for e in os.environ.get("ADMIN_EMAILS", "").split(",") if e.strip()}


def provider_from_claims(iss, sub):
    """Which identity provider vouched for this person.  Auth0 subjects look like 'facebook|123' / 'google-oauth2|123'."""
    sub, iss = str(sub or ""), str(iss or "")
    if "|" in sub:
        p = sub.split("|", 1)[0].lower()
        return {"google-oauth2": "google", "windowslive": "microsoft", "waad": "microsoft"}.get(p, p)
    for needle, name in (("accounts.google.com", "google"), ("microsoftonline", "microsoft"), ("auth0.com", "auth0"),
                         ("okta.com", "okta"), ("apple.com", "apple")):
        if needle in iss:
            return name
    return (iss.split("//")[-1].split("/")[0] or "oidc")[:30]


def make_user(iss, sub, email, name, email_verified, dev=False):
    """Pure function (unit-tested): builds the user dict from verified token claims."""
    provider = provider_from_claims(iss, sub)
    email = (email or "").strip().lower() or None
    # an email only counts for admin rights if the provider says it is verified
    is_admin = bool(email and email_verified and email in admin_emails())
    return {"uid": f"{provider}:{sub}", "provider": provider, "email": email, "name": name or (email.split("@")[0] if email else "User"),
            "email_verified": bool(email_verified), "is_admin": is_admin, "guest": False}


def guest_user():
    """Used only when no [auth] section exists (local development).  Admin only if STOCKMATRIX_DEV_ADMIN=1."""
    return {"uid": "guest:local", "provider": "guest", "email": None, "name": "Guest", "email_verified": False,
            "is_admin": os.environ.get("STOCKMATRIX_DEV_ADMIN") == "1", "guest": True}


# ---------------------------------------------------------------------------- Streamlit glue
def configured(st):
    try:
        return "auth" in st.secrets and bool(st.secrets["auth"].get("redirect_uri"))
    except Exception:                      # no secrets.toml at all
        return False


def provider_names(st):
    try:
        return [k for k, v in st.secrets["auth"].items() if isinstance(v, dict) or hasattr(v, "keys")]
    except Exception:
        return []


def login_options(names):
    """-> {'login': [(key, label)], 'signup': [(key, label)]} from the [auth.*] section names.

    A section called '<name>_signup' is the same provider configured to open on its "create account" screen
    (for Auth0: client_kwargs = { screen_hint = "signup" }).  Without one, sign-up uses the normal provider, whose own
    screen has a "Sign up" link."""
    base = [n for n in names if not n.endswith("_signup")]
    label = lambda n: LABELS.get(n, n.replace("_", " ").title())
    return {"login": [(n, label(n)) for n in base],
            "signup": [(n + "_signup" if n + "_signup" in names else n, label(n)) for n in base]}


def current_user(st):
    if not configured(st):
        return guest_user()
    u = st.user
    if not getattr(u, "is_logged_in", False):
        return None
    return make_user(u.get("iss"), u.get("sub"), u.get("email"), u.get("name"), u.get("email_verified"))
