"""오케스트레이터: 개발 → 검수(수정 필요) → 수정 → 검수(통과) → 문서, 최대 반복, 테스트 우선."""

import pytest

from coding_agent.gateway_client import Completion
from coding_agent.orchestrator import AgentError, Orchestrator
from coding_agent.review import ReviewParseError
from coding_agent.roles import Role
from coding_agent.tracelog import TraceLog, load
from coding_agent.workspace import UnsafePath, Workspace

ROLES = {
    "developer": Role("developer", "dev", "dev prompt"),
    "reviewer": Role("reviewer", "review", "review prompt"),
    "documenter": Role("documenter", "docs", "docs prompt"),
}

CODE_V1 = "=== FILE: add.py ===\ndef add(a, b):\n    return a - b\n=== END FILE ===\n"
CODE_V2 = "=== FILE: add.py ===\ndef add(a, b):\n    return a + b\n=== END FILE ===\n"
FIX = ('{"verdict": "fix", "issues": [{"severity": "high", "category": "bug", '
       '"file": "add.py", "line": 2, "message": "빼기를 하고 있음"}]}')
PASS = '{"verdict": "pass", "issues": []}'


class Scripted:
    """alias 별로 미리 정한 답을 순서대로 돌려주는 가짜 게이트웨이 클라이언트."""

    def __init__(self, script):
        self.script = {k: list(v) for k, v in script.items()}
        self.calls = []

    def complete(self, alias, messages, *, temperature=None, max_tokens=None):
        self.calls.append((alias, messages[-1]["content"]))
        text = self.script[alias].pop(0)
        fell_back = alias == "review"  # 검수에서 폴백이 일어났다고 가정
        return Completion(text=text, alias=alias, provider="p", model="m",
                          attempts="a/x:rate_limited,b/y:success" if fell_back else "a/x:success",
                          prompt_tokens=10, completion_tokens=5, cost_usd=0.001,
                          latency_s=0.01, finish_reason="stop")


def make(tmp_path, script, **kw):
    client = Scripted(script)
    ws = Workspace(tmp_path / "ws")
    trace = TraceLog(tmp_path / "traces", run_id="t")
    return Orchestrator(client, ROLES, ws, trace, **kw), client, ws, trace


def test_fix_then_pass_then_docs(tmp_path):
    orch, client, ws, trace = make(tmp_path, {
        "dev": [CODE_V1, CODE_V2], "review": [FIX, PASS], "docs": ["# add\n"]})
    r = orch.run("add 함수를 만들어라")
    assert r.passed and r.rounds == 2
    assert r.issues_total == 1 and r.issues_by_category["bug"] == 1
    assert r.fallbacks == 2  # review 호출 2번
    assert abs(r.cost_usd - 0.005) < 1e-9
    assert "return a + b" in ws.read_all()["add.py"]
    assert ws.read_all()["README.md"] == "# add\n"
    # 수정 단계에서 개발자에게 지적이 전달됐는지
    fix_prompt = client.calls[2][1]
    assert "빼기를 하고 있음" in fix_prompt
    events = [e["event"] for e in load(trace.path)]
    assert events[0] == "start" and events[-1] == "finish"


def test_stops_after_max_rounds(tmp_path):
    orch, _, _, _ = make(tmp_path, {
        "dev": [CODE_V1, CODE_V1], "review": [FIX, FIX], "docs": ["d"]}, max_review_rounds=2)
    r = orch.run("task")
    assert not r.passed and r.rounds == 2
    assert r.remaining_issues[0].message == "빼기를 하고 있음"


def test_failing_tests_override_review_pass(tmp_path):
    test_file = ("=== FILE: test_add.py ===\nfrom add import add\n\n"
                 "def test_add():\n    assert add(1, 2) == 3\n=== END FILE ===\n")
    orch, client, _, _ = make(tmp_path, {
        "dev": [CODE_V1 + test_file, CODE_V2], "review": [PASS, PASS], "docs": ["d"]},
        test_command="python -m pytest -q -p no:cacheprovider")
    r = orch.run("task")
    assert r.passed and r.rounds == 2  # 1회차는 리뷰가 pass 여도 테스트 실패라 수정
    assert "테스트 실패 출력" in client.calls[2][1]


def test_review_format_retry(tmp_path):
    orch, client, _, _ = make(tmp_path, {
        "dev": [CODE_V2], "review": ["좋아 보입니다!", PASS], "docs": ["d"]})
    r = orch.run("task")
    assert r.passed
    assert sum(1 for a, _ in client.calls if a == "review") == 2


def test_develop_first_then_refine_on_fork(tmp_path):
    # 평가 방식: 1회차 개발 하나를 복사해 서로 다른 검수 설정으로 이어간다
    orch, _, ws, trace = make(tmp_path, {"dev": [CODE_V1], "review": [], "docs": []})
    orch.develop_first("task")
    fork = ws.fork(tmp_path / "fork")
    orch2 = Orchestrator(Scripted({"dev": [CODE_V2], "review": [FIX, PASS], "docs": []}),
                         ROLES, fork, trace, write_docs=False)
    r = orch2.refine("task")
    assert r.passed and r.rounds == 2 and r.calls == 3  # 검수 2 + 수정 1, 1회차 개발은 세지 않음
    assert "return a - b" in ws.read_all()["add.py"]
    assert "return a + b" in fork.read_all()["add.py"]


def events(trace, name):
    return [e for e in load(trace.path) if e["event"] == name]


def test_trace_keeps_review_issues(tmp_path):
    orch, _, _, trace = make(tmp_path, {"dev": [CODE_V1, CODE_V2], "review": [FIX, PASS], "docs": ["d"]})
    orch.run("task")
    first, second = events(trace, "review")
    assert first["issue_list"] == [{"severity": "high", "category": "bug", "file": "add.py", "line": 2,
                                    "message": "빼기를 하고 있음"}]
    assert second["issue_list"] == []
    assert not events(trace, "format_error")
    assert "return a - b" not in trace.path.read_text(encoding="utf-8")  # 정상 출력의 본문은 남기지 않는다


@pytest.mark.parametrize("answer, exc, error", [
    ("고쳤습니다.", AgentError, "no file blocks"),
    ("=== FILE: a.py ===\nx = 1\n", AgentError, "1 unclosed file block(s)"),
    ("=== FILE: ../a.py ===\nx = 1\n=== END FILE ===\n", UnsafePath, "path escapes workspace: ../a.py"),
])
def test_trace_keeps_raw_text_of_bad_developer_output(tmp_path, answer, exc, error):
    orch, _, _, trace = make(tmp_path, {"dev": [CODE_V1, answer], "review": [FIX], "docs": []})
    with pytest.raises(exc):
        orch.run("task")
    (e,) = events(trace, "format_error")
    assert (e["role"], e["step"], e["round"], e["error"], e["raw"]) == ("developer", "fix", 1, error, answer)


def test_trace_warns_when_only_some_files_are_closed(tmp_path):
    # 닫힌 파일은 그대로 쓰고 계속 진행하지만, 하나를 잃었다는 기록은 남긴다
    orch, _, ws, trace = make(tmp_path, {
        "dev": [CODE_V2 + "=== FILE: b.py ===\nx = 1\n"], "review": [PASS], "docs": ["d"]})
    assert orch.run("task").passed
    assert "b.py" not in ws.read_all()
    assert events(trace, "format_error")[0]["error"] == "1 unclosed file block(s)"


def test_trace_keeps_both_bad_reviews(tmp_path):
    orch, _, _, trace = make(tmp_path, {"dev": [CODE_V2], "review": ["좋아요", "정말 좋아요"], "docs": []})
    with pytest.raises(ReviewParseError):
        orch.run("task")
    assert [(e["step"], e["raw"]) for e in events(trace, "format_error")] == [
        ("review", "좋아요"), ("review_retry", "정말 좋아요")]
