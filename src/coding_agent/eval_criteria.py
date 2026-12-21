"""에이전트 평가 판정 규칙. docs/eval-protocol.md 의 '4. 판정 규칙' 을 코드로 옮긴 것.

실행 전에 고정한 기준이므로, 결과를 보고 숫자를 바꾸지 않는다.
바꿀 때는 문서의 변경 이력과 함께 바꾼다.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Criteria:
    max_infra_error_rate: float = 0.10  # 이보다 많이 중단되면 무효
    min_tasks: int = 6                   # 이보다 적으면 참고용
    min_pass_diff: int = 2               # 통과 수 차이
    min_rate_diff: float = 0.20          # 통과율 차이


@dataclass
class ModeStats:
    runs: int = 0          # 과제×반복
    passed: int = 0
    infra_errors: int = 0  # 게이트웨이·네트워크 오류. 분모에서 뺀다
    agent_errors: int = 0  # 형식 오류 등. 실패로 센다
    tokens: int = 0
    wall_s: float = 0.0
    rounds: int = 0
    issues: int = 0
    fallbacks: int = 0

    @property
    def valid_runs(self) -> int:
        return self.runs - self.infra_errors

    @property
    def pass_rate(self) -> float:
        return self.passed / self.valid_runs if self.valid_runs else 0.0

    @property
    def infra_rate(self) -> float:
        return self.infra_errors / self.runs if self.runs else 0.0


@dataclass
class Verdict:
    outcome: str  # invalid | reference_only | ceiling | floor | roles_better | single_better | no_difference
    label: str
    reasons: list[str] = field(default_factory=list)


LABELS = {
    "invalid": "무효",
    "reference_only": "참고용 (표본 부족)",
    "ceiling": "구분 불가 (두 모드 모두 100%)",
    "floor": "구분 불가 (두 모드 모두 0%)",
    "roles_better": "roles 우세",
    "single_better": "single 우세",
    "no_difference": "차이 없음",
}


def judge(roles: ModeStats, single: ModeStats, n_tasks: int, c: Criteria = Criteria()) -> Verdict:
    def v(outcome: str, *reasons: str) -> Verdict:
        return Verdict(outcome, LABELS[outcome], list(reasons))

    for name, s in (("roles", roles), ("single", single)):
        if s.runs == 0 or s.valid_runs == 0:
            return v("invalid", f"{name}: 유효 실행 없음")
        if s.infra_rate > c.max_infra_error_rate:
            return v("invalid", f"{name}: 인프라 중단 {s.infra_errors}/{s.runs} "
                                f"(> {c.max_infra_error_rate:.0%})")
    if n_tasks < c.min_tasks:
        return v("reference_only", f"과제 {n_tasks}개 < {c.min_tasks}개")
    if roles.pass_rate == 1.0 and single.pass_rate == 1.0:
        return v("ceiling", "과제가 너무 쉬움")
    if roles.pass_rate == 0.0 and single.pass_rate == 0.0:
        return v("floor", "과제가 너무 어려움")

    diff = roles.passed - single.passed
    rate_diff = roles.pass_rate - single.pass_rate
    detail = f"통과 수 차이 {diff:+d}, 통과율 차이 {rate_diff * 100:+.0f}%p"
    if abs(diff) >= c.min_pass_diff and abs(rate_diff) >= c.min_rate_diff:
        return v("roles_better" if diff > 0 else "single_better", detail)
    return v("no_difference", detail,
             f"기준: 통과 수 {c.min_pass_diff} 이상, 통과율 {c.min_rate_diff * 100:.0f}%p 이상")
