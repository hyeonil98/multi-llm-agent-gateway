"""작업 흐름: 개발 → (테스트) → 검수 → 수정 → ... → 문서.

    1. developer 가 작업 설명을 보고 파일을 작성한다
    2. test_command 가 있으면 작업 폴더에서 테스트를 돌린다
    3. reviewer 가 작업 설명, 전체 파일, 이번 diff, 테스트 결과를 보고 판정한다
       - 리뷰가 pass 라도 테스트가 실패했으면 fix 로 본다 (테스트가 리뷰보다 우선)
    4. fix 면 지적 목록과 테스트 결과를 developer 에게 돌려주고 2로 (최대 max_review_rounds 번)
    5. documenter 가 최종 코드로 README.md 를 쓴다

N 번 안에 통과하지 못해도 멈추지 않고 문서까지 쓴 뒤 passed=False 로 끝낸다.
사람이 이어서 볼 수 있도록 마지막 상태와 남은 지적을 남기는 편이 낫다고 판단했다.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

from coding_agent.gateway_client import ChatClient, Completion
from coding_agent.review import ReviewIssue, ReviewParseError, ReviewResult, parse_review
from coding_agent.roles import Role
from coding_agent.tracelog import TraceLog
from coding_agent.workspace import TestRun, UnsafePath, Workspace, lost_blocks, parse_files


@dataclass
class RunResult:
    passed: bool
    rounds: int  # 검수 횟수
    issues_by_category: Counter[str] = field(default_factory=Counter)
    issues_total: int = 0
    calls: int = 0
    tokens: int = 0  # 입력+출력 토큰 합. 가격표가 없어도 잴 수 있는 비용 대리 지표
    fallbacks: int = 0
    cost_usd: float = 0.0
    cost_unknown_calls: int = 0
    remaining_issues: list[ReviewIssue] = field(default_factory=list)
    files: list[str] = field(default_factory=list)


class AgentError(RuntimeError):
    pass


class Orchestrator:
    def __init__(self, client: ChatClient, roles: dict[str, Role], workspace: Workspace,
                 trace: TraceLog, *, max_review_rounds: int = 3, test_command: str | None = None,
                 test_timeout: float = 120, write_docs: bool = True) -> None:
        self.client = client
        self.roles = roles
        self.ws = workspace
        self.trace = trace
        self.max_rounds = max_review_rounds
        self.test_command = test_command
        self.test_timeout = test_timeout
        self.write_docs = write_docs
        self._result = RunResult(passed=False, rounds=0)

    # ------------------------------------------------------------------ 호출 도우미

    def _call(self, role_name: str, user: str, step: str, round_: int) -> Completion:
        role = self.roles[role_name]
        messages = [{"role": "system", "content": role.system_prompt},
                    {"role": "user", "content": user}]
        c = self.client.complete(role.alias, messages, temperature=role.temperature,
                                 max_tokens=role.max_tokens)
        r = self._result
        r.calls += 1
        r.tokens += c.prompt_tokens + c.completion_tokens
        r.fallbacks += c.fell_back
        if c.cost_usd is None:
            r.cost_unknown_calls += 1
        else:
            r.cost_usd += c.cost_usd
        self.trace.call(step, round_, role_name, c)
        return c

    def _develop(self, user: str, step: str, round_: int) -> list[str]:
        c = self._call("developer", user, step, round_)
        files = parse_files(c.text)
        lost = lost_blocks(c.text)
        if lost:
            self._format_error("developer", step, round_, c, f"{lost} unclosed file block(s)")
        if not files:
            if not lost:
                self._format_error("developer", step, round_, c, "no file blocks")
            raise AgentError("developer output has no '=== FILE: ... ===' blocks")
        if c.finish_reason == "length":
            # 출력이 잘렸으면 마지막 파일이 불완전할 수 있다
            self.trace.write("warning", step=step, round=round_, message="developer output truncated")
        try:
            return self.ws.write_files(files)
        except UnsafePath as e:
            self._format_error("developer", step, round_, c, str(e))
            raise

    def _format_error(self, role: str, step: str, round_: int, c: Completion, error: str) -> None:
        """형식이 틀린 답은 원문을 남긴다. 원문이 없으면 왜 실패했는지 나중에 알 수 없다."""
        self.trace.write("format_error", step=step, round=round_, role=role, error=error,
                         finish_reason=c.finish_reason, raw=c.text)

    def _review(self, task: str, tests: TestRun | None, round_: int) -> ReviewResult:
        test_part = (f"\n\n## 테스트 결과 (exit {tests.exit_code})\n```\n{tests.output}\n```"
                     if tests else "\n\n## 테스트\n(테스트 명령 없음)")
        user = (f"## 작업\n{task}\n\n## 전체 파일\n{self.ws.render()}\n\n## 이번 변경 (diff)\n"
                f"```diff\n{self.ws.diff()}\n```{test_part}\n\n정해진 JSON 형식으로만 답하세요.")
        c = self._call("reviewer", user, "review", round_)
        try:
            return parse_review(c.text)
        except ReviewParseError as e:
            self._format_error("reviewer", "review", round_, c, str(e))
            # 형식이 깨지면 한 번만 다시 요청한다
            retry = user + "\n\n이전 답이 JSON 형식이 아니었습니다. 설명 없이 JSON 객체 하나만 출력하세요."
            c = self._call("reviewer", retry, "review_retry", round_)
            try:
                return parse_review(c.text)
            except ReviewParseError as e2:
                self._format_error("reviewer", "review_retry", round_, c, str(e2))
                raise

    # ------------------------------------------------------------------ 실행

    def run(self, task: str) -> RunResult:
        self.develop_first(task)
        return self.refine(task)

    def develop_first(self, task: str) -> list[str]:
        """1회차 개발만 한다. 평가에서는 이 결과를 복사해 두 모드가 공유한다 (refine 을 따로 부름)."""
        self.trace.write("start", task_chars=len(task), max_rounds=self.max_rounds,
                         aliases={k: v.alias for k, v in self.roles.items()})
        files = self._develop(
            f"## 작업\n{task}\n\n## 현재 작업 폴더\n{self.ws.render()}", "develop", 0)
        self.trace.write("files_written", round=0, files=files)
        return files

    def refine(self, task: str) -> RunResult:
        """작업 폴더의 현재 코드를 테스트·검수·수정하고 문서를 쓴다."""
        r = self._result
        review: ReviewResult | None = None
        for round_ in range(1, self.max_rounds + 1):
            tests = self.ws.run(self.test_command, self.test_timeout) if self.test_command else None
            if tests:
                self.trace.write("tests", round=round_, ok=tests.ok, exit_code=tests.exit_code)

            review = self._review(task, tests, round_)
            r.rounds = round_
            r.issues_total += len(review.issues)
            r.issues_by_category.update(i.category for i in review.issues)

            tests_failed = tests is not None and not tests.ok
            passed = review.verdict == "pass" and not review.blocking and not tests_failed
            self.trace.write("review", round=round_, verdict=review.verdict, passed=passed,
                             tests_failed=tests_failed, issues=len(review.issues),
                             blocking=len(review.blocking),
                             categories=dict(Counter(i.category for i in review.issues)),
                             summary=review.summary, issue_list=[i.model_dump() for i in review.issues])
            if passed:
                r.passed = True
                break
            if round_ == self.max_rounds:
                break

            issues = "\n".join(f"- {i.render()}" for i in review.issues) or "- (지적 없음)"
            test_note = (f"\n\n## 테스트 실패 출력\n```\n{tests.output}\n```" if tests_failed else "")
            files = self._develop(
                f"## 작업\n{task}\n\n## 현재 파일\n{self.ws.render()}\n\n## 검수 지적\n{issues}"
                f"{test_note}\n\n지적을 반영해서 바뀐 파일만 전체 내용으로 다시 출력하세요.",
                "fix", round_)
            self.trace.write("files_written", round=round_, files=files)

        if review is not None and not r.passed:
            r.remaining_issues = review.issues

        if self.write_docs:
            c = self._call("documenter", f"## 작업\n{task}\n\n## 최종 파일\n{self.ws.render()}",
                           "docs", r.rounds)
            self.ws.write_files({"README.md": c.text.strip() + "\n"})

        r.files = sorted(self.ws.read_all())
        self.trace.write("finish", passed=r.passed, rounds=r.rounds, issues_total=r.issues_total,
                         categories=dict(r.issues_by_category), calls=r.calls,
                         fallbacks=r.fallbacks, cost_usd=round(r.cost_usd, 6),
                         cost_unknown_calls=r.cost_unknown_calls)
        return r
