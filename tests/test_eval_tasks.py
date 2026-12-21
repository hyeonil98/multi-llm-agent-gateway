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
    assert list((task / "reference").glob("*.py"))


@pytest.mark.parametrize("task", TASK_DIRS, ids=lambda p: p.name)
def test_reference_passes_hidden_tests(task, tmp_path):
    for f in (task / "reference").glob("*.py"):
        shutil.copy(f, tmp_path)
    shutil.copytree(task / "tests", tmp_path / "_eval_tests")
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "_eval_tests", "-p", "no:cacheprovider"],
                       cwd=tmp_path, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stdout[-2000:]
