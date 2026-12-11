"""Roles: Admin, Premium User, Standard User.

Admin     everything, plus the Admin dashboard.  Also anyone listed in ADMIN_EMAILS (verified email): those cannot be changed here.
Premium   sees the components the admin has enabled for Premium.
Standard  sees the components the admin has enabled for Standard (the default for every new sign-in).

The role is stored on the user's row; no stored role means Standard.  What each non-admin role can see is set in Admin > Visibility.
"""
ADMIN, PREMIUM, STANDARD = "admin", "premium", "standard"
ROLES = (ADMIN, PREMIUM, STANDARD)
LABEL = {ADMIN: "Admin", PREMIUM: "Premium User", STANDARD: "Standard User"}
VIEW_ROLES = (PREMIUM, STANDARD)                 # roles whose visibility the admin configures


def effective(user, stored):
    """The role for this sign-in.  `user` is the dict straight from sign-in: a server-configured admin (ADMIN_EMAILS, or dev admin) is always
    Admin; anyone else gets the stored role, defaulting to Standard."""
    if user.get("is_admin"):
        return ADMIN
    return stored if stored in ROLES else STANDARD


def locked(email, admins):
    """True if this email is a server-configured admin (its role cannot be changed from the Admin tab)."""
    return bool(email) and email.strip().lower() in admins
