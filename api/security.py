"""Session tokens and Google ID-token verification.

Sign-in flow (the same for web and mobile): the client signs the person in with Google and gets a Google ID token; it posts that token to
POST /auth/google; we verify it (signature, audience, issuer, expiry) and return OUR session token.  Passwords are never handled.
The session token is a signed JWT that carries who the person is; their role is looked up on every request, so a role change applies at once."""
import os
import secrets
import time
import uuid

import jwt

from . import settings

ISSUER = "stockmatrix-api"
_dev_secret = secrets.token_urlsafe(32)               # used only when API_DEV_AUTH=1 and API_SECRET is not set; sessions end when the server restarts


class AuthError(Exception):
    pass


def secret():
    s = os.environ.get("API_SECRET", "")
    if s:
        return s
    if settings.dev_auth_enabled():
        return _dev_secret
    raise AuthError("API_SECRET is not set")


def issue(user, days=None):
    """Session token for a user dict from auth.make_user / auth.guest_user."""
    now = int(time.time())
    claims = {"iss": ISSUER, "sub": user["uid"], "provider": user["provider"], "email": user.get("email"), "name": user.get("name"),
              "email_verified": bool(user.get("email_verified")), "guest": bool(user.get("guest")), "sid": uuid.uuid4().hex[:12],
              "iat": now, "exp": now + 86400 * (days or settings.session_days()), "idp_iss": user.get("idp_iss"), "idp_sub": user.get("idp_sub")}
    return jwt.encode(claims, secret(), algorithm="HS256")


def decode(token):
    try:
        return jwt.decode(token, secret(), algorithms=["HS256"], issuer=ISSUER, options={"require": ["exp", "sub", "iat"]})
    except jwt.PyJWTError as e:
        raise AuthError("Your session has expired. Please sign in again.") from e


_jwks = None
GOOGLE_ISSUERS = ["https://accounts.google.com", "accounts.google.com"]


def verify_google(id_token):
    """Verified claims of a Google ID token.  Replaced in tests; calls Google's public keys in production."""
    global _jwks
    ids = settings.google_client_ids()
    if not ids:
        raise AuthError("Google sign-in is not configured on the server (GOOGLE_CLIENT_IDS).")
    try:
        _jwks = _jwks or jwt.PyJWKClient("https://www.googleapis.com/oauth2/v3/certs", cache_keys=True)
        key = _jwks.get_signing_key_from_jwt(id_token).key
        return jwt.decode(id_token, key, algorithms=["RS256"], audience=ids, issuer=GOOGLE_ISSUERS, options={"require": ["exp", "iat", "sub"]})
    except jwt.PyJWTError as e:
        raise AuthError("Google sign-in could not be verified. Please try again.") from e


google_verifier = verify_google               # tests swap this
