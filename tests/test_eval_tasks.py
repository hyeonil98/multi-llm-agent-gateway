"""평가 과제 자체를 검사한다 (docs/eval-protocol.md '3. 과제 기준').

과제의 숨은 테스트가 틀리면 에이전트가 맞게 풀어도 실패로 채점된다.
참고 구현(reference/)이 숨은 테스트를 통과하는지 커밋마다 확인한다. 네트워크·API 없음.
"""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

TASKS = Path(__file__).resolve().parents[1] / "eval" / "tasks"
TASK_DIRS = sorted(p for p in TASKS.iterdir() if p.is_dir())


def test_enough_tasks():
    # 판정 규칙의 최소 과제 수 (eval_criteria.Criteria.min_tasks) 이상
    from coding_agent.eval_criteria import Criteria
    assert len(TASK_DIRS) >= Criteria().min_tasks


@pytest.mark.parametrize("task", TASK_DIRS, ids=lambda p: p.name)
def test_task_layout(task):
    assert (task / "task.md").read_text(encoding="utf-8").strip()
    meta = yaml.safe_load((task / "meta.yaml").read_text(encoding="utf-8"))
    assert meta["difficulty"] in {"easy", "medium", "hard"}
    assert meta["kind"] in {"implement", "bugfix"}
    assert list((task / "tests").glob("test_*.py"))
    assert list((task / "reference").rglob("*.py"))


def _pytest(cwd: Path, target: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-m", "pytest", "-q", target, "-p", "no:cacheprovider"],
                          cwd=cwd, capture_output=True, text=True, timeout=120)


@pytest.mark.parametrize("task", TASK_DIRS, ids=lambda p: p.name)
def test_reference_passes_hidden_tests(task, tmp_path):
    shutil.copytree(task / "reference", tmp_path, dirs_exist_ok=True)
    shutil.copytree(task / "tests", tmp_path / "_eval_tests")
    r = _pytest(tmp_path, "_eval_tests")
    assert r.returncode == 0, r.stdout[-2000:]


STARTER_TASKS = [t for t in TASK_DIRS if (t / "starter").is_dir()]


@pytest.mark.parametrize("task", STARTER_TASKS, ids=lambda p: p.name)
def test_starter_fails_hidden_tests(task, tmp_path):
    # starter(기존 코드)가 이미 숨은 테스트를 통과하면 과제가 아니다
    shutil.copytree(task / "starter", tmp_path, dirs_exist_ok=True)
    shutil.rmtree(tmp_path / "tests", ignore_errors=True)
    shutil.copytree(task / "tests", tmp_path / "_eval_tests")
    assert _pytest(tmp_path, "_eval_tests").returncode != 0


@pytest.mark.parametrize("task", [t for t in STARTER_TASKS if (t / "starter" / "tests").is_dir()],
                         ids=lambda p: p.name)
def test_reference_keeps_starter_tests_passing(task, tmp_path):
    # 기존 테스트는 starter 에서도, 참고 구현에서도 통과해야 한다 (명세와 모순되는 기존 테스트 금지)
    shutil.copytree(task / "starter", tmp_path / "s")
    assert _pytest(tmp_path / "s", "tests").returncode == 0
    shutil.copytree(task / "reference", tmp_path / "r")
    shutil.copytree(task / "starter" / "tests", tmp_path / "r" / "tests")
    r = _pytest(tmp_path / "r", "tests")
    assert r.returncode == 0, r.stdout[-2000:]
