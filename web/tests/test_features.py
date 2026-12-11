from stockmatrix import features as F
from stockmatrix.cache import Cache


def test_everything_is_visible_by_default_and_ids_are_unique():
    c = Cache(":memory:")
    F.show_all(c)
    assert F.hidden(c, "standard") == frozenset() and F.hidden(c, "premium") == frozenset()
    assert len(F.BY_ID) == len(F.REGISTRY) and {f.group for f in F.REGISTRY} == set(F.GROUPS)


def test_roles_are_independent_and_persist():
    c = Cache(":memory:")
    F.show_all(c)
    F.set_visible(c, "research.levels", "standard", False)
    F.set_visible(c, "tab.sectors", "premium", False)
    assert F.hidden(c, "standard") == {"research.levels"} and F.hidden(c, "premium") == {"tab.sectors"}
    F.set_visible(c, "research.levels", "standard", True)
    assert F.hidden(c, "standard") == frozenset()
    F.set_visible(c, "no.such.thing", "standard", False)                 # ignored
    F.set_visible(c, "tab.market", "admin", False)                       # admin cannot be restricted
    assert F.hidden(c, "standard") == frozenset() and F.hidden(c, "admin") == frozenset()
    F.show_all(c)
    assert F.hidden(c, "premium") == frozenset()


def test_settings_saved_before_roles_existed_still_apply_to_both_roles():
    c = Cache(":memory:")
    c.set(F.KEY, ["research.call", "bogus"], 1000)
    assert F.hidden(c, "standard") == {"research.call"} and F.hidden(c, "premium") == {"research.call"}
    F.set_visible(c, "tab.planner", "standard", False)                   # once a role has its own list the old one no longer applies to it
    assert F.hidden(c, "standard") == {"research.call", "tab.planner"} and F.hidden(c, "premium") == {"research.call"}


def test_visible_and_report_rule():
    h = frozenset({"research.call"})
    assert not F.visible("research.call", h) and F.visible("research.plan", h) and F.visible("unknown", h)
    assert F.report_allowed(lambda fid: True)
    for gone in ("research.call", "research.levels", "research.plan", "research.report"):
        assert not F.report_allowed(lambda fid, g=gone: fid != g)


def test_standard_has_public_safe_defaults_and_premium_sees_everything():
    c = Cache(":memory:")
    std = F.hidden(c, "standard")
    assert {"research.call", "tab.planner", "research.levels", "market.momentum", "research.tab.ai", "market.indices"} <= std
    assert not F.hidden(c, "premium") and not F.hidden(c, "admin")
    F.set_visible(c, "research.call", "standard", True)
    assert "research.call" not in F.hidden(c, "standard") and "tab.planner" in F.hidden(c, "standard")
    F.restore_defaults(c)
    assert "research.call" in F.hidden(c, "standard")
    assert not F.report_allowed(lambda fid: fid not in F.hidden(c, "standard"))
