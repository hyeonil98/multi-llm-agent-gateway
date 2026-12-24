"""eval/run_eval.py 를 모델 호출 없이 끝까지 돌려 본다. 유료 실행 도중에야 드러날 문제를 미리 잡는다."""

import importlib.util
import json
from pathlib import Path

import httpx
import openai
import pytest

from coding_agent.config import load_agent_config
from coding_agent.gateway_client import Completion
from gateway.config import load_config

REPO = Path(__file__).resolve().parents[1]
TASK = "011-business-hours"
SOLUTION = (REPO / "eval" / "tasks" / TASK / "reference" / "bizhours.py").read_text(encoding="utf-8")
OWN_TEST = "from bizhours import business_seconds\n\ndef test_callable():\n    assert callable(business_seconds)\n"


def blocks(**files):
    return "".join(f"=== FILE: {k.replace('__', '.')} ===\n{v}\n=== END FILE ===\n" for k, v in files.items())


class StubClient:
    """1회차에는 틀린 코드를 내고, 검수 지적을 받으면 참고 구현을 낸다."""

    fail_alias: str | None = None
    crash = False
    abort_on_fix = False  # 1회차부터 맞는 코드를 내지만, 수정 단계에서 파일 블록 없이 답한다

    def __init__(self, *_, **__):
        self.reviews = 0

    def complete(self, alias, messages, *, temperature=None, max_tokens=None):
        user = messages[-1]["content"]
        if alias == self.fail_alias:
            raise openai.APIConnectionError(request=httpx.Request("POST", "http://x"))
        if "정해진 JSON 형식으로만" in user:
            if self.crash:
                raise RuntimeError("boom")
            # 참고 구현에만 있는 함수로 고쳐졌는지 본다
            fixed = "def add_business_seconds(" in user and not self.abort_on_fix
            text = json.dumps({"verdict": "pass"} if fixed else
                              {"verdict": "fix", "issues": [{"category": "bug", "message": "미구현"}]})
        elif "## 검수 지적" in user:
            text = "고쳤습니다." if self.abort_on_fix else blocks(bizhours__py=SOLUTION)
        else:
            stub = "def business_seconds(*a):\n    raise NotImplementedError\n"
            if self.abort_on_fix:
                stub = SOLUTION
            text = blocks(bizhours__py=stub, test_own__py=OWN_TEST)
        return Completion(text, alias, "p", "m", "p/m:success", 10, 5, 0.5, 0.0, "stop")


@pytest.fixture
def run(tmp_path, monkeypatch, capsys):
    spec = importlib.util.spec_from_file_location("run_eval", REPO / "eval" / "run_eval.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    monkeypatch.setattr(mod, "ROOT", tmp_path)

    def go(*extra, **attrs):
        monkeypatch.setattr(mod, "GatewayClient", type("C", (StubClient,), attrs))
        monkeypatch.setattr("sys.argv", ["run_eval.py", "--config", str(REPO / "config" / "agent.eval.yaml"),
                                         "--single-alias", "eval-dev", "--tasks", TASK, "--no-docs", "--save",
                                         "--out", str(tmp_path / "runs"), *extra])
        code = mod.main()
        saved = list((tmp_path / "docs" / "measurements").glob("*.md"))
        assert len(saved) == 1
        return code, saved[0].read_text(encoding="utf-8")

    return go


def test_full_flow_rescues_and_counts_cost(run):
    code, text = run()
    assert code == 0
    assert "숨은 테스트 통과 0/1" in text  # 1회차는 실패
    assert text.count("| 100% (1/1) |") == 2  # 두 모드 모두 검수로 살림
    assert text.count("$2.000") == 4  # 모드별 표와 실행별 표: 1회차 + 검수 2 + 수정 1
    assert "전체 실제 비용: $3.50" in text  # 1회차 0.5 + 모드마다 1.5
    assert "참고용" in text


def test_agent_abort_counts_as_failure_even_if_hidden_tests_pass(run, tmp_path):
    # 평가 절차 2절: 에이전트 중단은 남은 코드가 숨은 테스트를 통과해도 실패로 센다
    code, text = run(abort_on_fix=True)
    assert code == 0
    assert "숨은 테스트 통과 1/1" in text  # 1회차 코드는 맞다
    assert text.count("| 0% (0/1) | 0 | 1 |") == 2  # 인프라 중단 0, 에이전트 중단 1
    assert text.count("| 0 | 0 | 1 |\n") == 2  # 폴백 0, 살림 0, 망침 1
    assert "| hard | 0/1 | 0/1 |" in text
    assert text.count("O (agent:AgentError, 실패로 셈)") == 2  # 채점 결과 자체는 숨기지 않는다
    trace = "".join(p.read_text(encoding="utf-8") for p in tmp_path.rglob("roles_*.jsonl"))
    assert '"raw": "고쳤습니다."' in trace  # 원인을 되짚을 원문
    assert "\"error\": \"developer output has no" in trace


def test_infra_failures_stop_early_without_verdict(run):
    code, text = run("--repeat", "5", fail_alias="eval-review")
    assert code == 1
    assert "판정: 없음" in text and "인프라 중단이 허용치 초과 (1/5" in text


def test_cost_limit_stops_early(run):
    code, text = run("--repeat", "3", "--max-cost-usd", "2", "--modes", "roles")
    assert code == 1
    assert "비용 상한 $2 도달 (1/3" in text


def test_first_only_skips_review(run):
    code, text = run("--first-only", "--repeat", "2", fail_alias="eval-review")
    assert code == 0  # 검수 별칭을 부르면 인프라 중단이 난다
    assert "1회차만 실행" in text and "## 모드별" not in text
    assert f"| {TASK} | 0 | 2 | 0 | 0 |" in text  # 통과 0, 테스트 실패 2
    assert "전체 실제 비용: $1.00" in text


def test_first_only_stops_on_infra_failure(run):
    code, text = run("--first-only", "--repeat", "5", fail_alias="eval-dev")
    assert code == 1
    assert "인프라 중단이 허용치 초과 (1/5" in text
    assert f"| {TASK} | 0 | 0 | 0 | 1 |" in text


def test_unexpected_error_still_saves_report(run):
    code, text = run(crash=True)
    assert code == 1
    assert "오류 RuntimeError" in text


def test_eval_configs_never_switch_models():
    gw = load_config(REPO / "config" / "gateway.eval.yaml")
    agent, _ = load_agent_config(REPO / "config" / "agent.eval.yaml")
    for role in agent.roles.values():
        targets = gw.models[role.alias].targets()
        assert len({(t.provider, t.model) for t in targets}) == 1
        assert f"{targets[0].provider}/{targets[0].model}" in gw.pricing
        assert agent.gateway.timeout_seconds > gw.resilience.timeout_seconds * len(targets)
