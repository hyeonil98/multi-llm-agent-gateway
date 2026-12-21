import pytest

from coding_agent.eval_criteria import ModeStats, judge


def s(runs=6, passed=3, infra=0):
    return ModeStats(runs=runs, passed=passed, infra_errors=infra)


@pytest.mark.parametrize("roles, single, n, outcome", [
    (s(infra=1), s(), 6, "invalid"),                   # 1/6 = 17% > 10%
    (s(runs=0, passed=0), s(), 6, "invalid"),
    (s(runs=4, passed=2), s(runs=4, passed=1), 4, "reference_only"),
    (s(passed=6), s(passed=6), 6, "ceiling"),
    (s(passed=0), s(passed=0), 6, "floor"),
    (s(passed=5), s(passed=3), 6, "roles_better"),     # +2, +33%p
    (s(passed=2), s(passed=4), 6, "single_better"),
    (s(passed=4), s(passed=3), 6, "no_difference"),    # +1 은 운으로 생길 수 있음
])
def test_judge(roles, single, n, outcome):
    assert judge(roles, single, n).outcome == outcome


def test_infra_errors_excluded_from_denominator():
    m = ModeStats(runs=20, passed=9, infra_errors=2)
    assert m.pass_rate == 0.5
    # 인프라 중단 10% 는 허용 (초과만 무효)
    assert judge(m, ModeStats(runs=20, passed=9), 10).outcome == "no_difference"


def test_both_thresholds_needed():
    # 반복 실행으로 실행 수가 많으면 2개 차이는 20%p 에 못 미친다
    r, sg = ModeStats(runs=30, passed=20), ModeStats(runs=30, passed=18)
    assert judge(r, sg, 6).outcome == "no_difference"
