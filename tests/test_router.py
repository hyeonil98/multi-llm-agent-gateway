"""라우터: 별칭 → 후보 목록, 꺼진 provider 제외."""

import pytest

from gateway.routing.router import Candidate, Router, UnknownModel


def test_candidates_in_order_and_disabled_provider_dropped():
    routes = {
        "default": [Candidate("claude", "c"), Candidate("gpt", "g"), Candidate("local", "q")],
        "only_gpt": [Candidate("gpt", "g")],
    }
    r = Router(routes, available={"claude", "local"})
    assert r.candidates("default") == [Candidate("claude", "c"), Candidate("local", "q")]
    assert r.aliases == ["default"]  # 후보가 하나도 없는 별칭은 빠짐
    with pytest.raises(UnknownModel):
        r.candidates("only_gpt")


def test_returns_copy():
    r = Router({"a": [Candidate("p", "m")]}, available={"p"})
    r.candidates("a").clear()
    assert r.candidates("a") == [Candidate("p", "m")]
