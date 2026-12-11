from stockmatrix import roles
from stockmatrix.analytics import Analytics


def seed(an, n=3):
    for i in range(n):
        an.upsert_user(f"google:{i}", "google", f"u{i}@x.com", f"User {i}")
    return an


def test_effective_role_rules():
    assert roles.effective({"is_admin": True}, None) == "admin" and roles.effective({"is_admin": True}, "standard") == "admin"
    assert roles.effective({"is_admin": False}, None) == "standard"
    assert roles.effective({"is_admin": False}, "premium") == "premium" and roles.effective({"is_admin": False}, "admin") == "admin"
    assert roles.effective({"is_admin": False}, "junk") == "standard"
    assert roles.locked("Boss@X.com ", {"boss@x.com"}) and not roles.locked("a@x.com", {"boss@x.com"}) and not roles.locked(None, {"boss@x.com"})


def test_roles_are_stored_counted_listed_and_audited():
    an = seed(Analytics(":memory:"), 4)
    assert an.get_role("google:0") is None and an.role_counts() == {"standard": 4}
    assert an.set_role("google:0", "premium", by="google:9") and an.set_role("google:1", "admin", by="google:9")
    assert an.get_role("google:0") == "premium" and an.role_counts() == {"admin": 1, "premium": 1, "standard": 2}
    df, n = an.list_users(role="premium")
    assert n == 1 and df.iloc[0]["uid"] == "google:0"
    df, n = an.list_users(role="standard")
    assert n == 2 and set(df["uid"]) == {"google:2", "google:3"}
    df, n = an.list_users(search="user 3")
    assert n == 1 and df.iloc[0]["role"] == "standard"
    assert an.list_users(limit=2)[0].shape[0] == 2 and an.list_users(limit=2)[1] == 4
    assert an.set_role("google:0", None, by="google:9") and an.get_role("google:0") is None
    ch = an.role_changes()
    assert list(ch["new_role"]) == ["standard", "admin", "premium"] and ch.iloc[0]["old_role"] == "premium"
    assert an.set_role("nobody", "admin") is False


def test_old_database_gets_the_role_column(tmp_path):
    import sqlite3
    p = str(tmp_path / "a.db")
    db = sqlite3.connect(p)
    db.execute("CREATE TABLE users (uid TEXT PRIMARY KEY, provider TEXT, email TEXT, name TEXT, first_seen INTEGER, last_seen INTEGER, visits INTEGER DEFAULT 0, consent_at INTEGER)")
    db.execute("INSERT INTO users (uid, provider, email, name, first_seen, last_seen) VALUES ('g:1','google','a@x.com','A',1,1)")
    db.commit()
    db.close()
    an = Analytics(p)
    assert an.get_role("g:1") is None and an.set_role("g:1", "premium") and an.get_role("g:1") == "premium"
