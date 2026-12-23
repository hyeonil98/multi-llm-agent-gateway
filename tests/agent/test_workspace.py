"""작업 폴더: 파일 블록 파싱, 경로 탈출 차단, diff, 명령 실행."""

import pytest

from coding_agent.workspace import UnsafePath, Workspace, parse_files


def test_parse_files():
    text = "설명\n=== FILE: a.py ===\nx = 1\n=== END FILE ===\n=== FILE: pkg/b.py ===\ny = 2\n=== END FILE ===\n"
    assert parse_files(text) == {"a.py": "x = 1\n", "pkg/b.py": "y = 2\n"}


@pytest.mark.parametrize("body", [
    "```python\nx = 1\n```\n",       # 코드 블록으로 감쌈
    "\n```py\nx = 1\n```\n\n",       # 앞뒤에 빈 줄
    "x = 1\n```\n",                  # 닫는 표시만 남음
    "x = 1\n===\n",                  # 구분선을 잘못 씀
    "```python\nx = 1\n```\n===\n",  # 둘 다
])
def test_parse_files_removes_format_leftovers(body):
    # 2026-12-24 평가의 1회차 실패 7건이 모두 이런 찌꺼기 때문에 난 SyntaxError 였다
    assert parse_files(f"=== FILE: a.py ===\n{body}=== END FILE ===\n") == {"a.py": "x = 1\n"}


@pytest.mark.parametrize("path, body", [
    ("README.md", "```bash\nrun\n```\n"),           # 문서는 코드 블록으로 시작하고 끝날 수 있다
    ("docs/a.rst", "제목\n===\n"),                   # rst 의 제목 밑줄
    ("a.py", 'DOC = """\n```\ncode\n```\n"""\n'),   # 문자열 안의 코드 블록
    ("a.py", "\nx = 1\n\n"),                        # 지울 것이 없으면 빈 줄도 그대로
    ("pkg/__init__.py", ""),
])
def test_parse_files_keeps_legitimate_content(path, body):
    assert parse_files(f"=== FILE: {path} ===\n{body}=== END FILE ===\n") == {path: body}


@pytest.mark.parametrize("bad", ["../evil.py", "/etc/passwd", "a/../../x"])
def test_path_escape_blocked(tmp_path, bad):
    with pytest.raises(UnsafePath):
        Workspace(tmp_path / "ws").write_files({bad: "x"})


def test_diff_and_render(tmp_path):
    ws = Workspace(tmp_path)
    ws.write_files({"a.py": "x = 1\n"})
    ws.write_files({"a.py": "x = 2\n"})
    d = ws.diff()
    assert "-x = 1" in d and "+x = 2" in d
    assert "=== FILE: a.py ===" in ws.render()


def test_run(tmp_path):
    ws = Workspace(tmp_path)
    ws.write_files({"ok.py": "print('hi')\n"})
    run = ws.run("python ok.py")
    assert run.ok and "hi" in run.output
    assert not ws.run("python -c 'import sys; sys.exit(3)'").ok


def test_run_sees_rewrite_of_same_size_within_a_second(tmp_path):
    # 수정 단계에서 a - b 를 a + b 로 고치면 크기가 같고 1초 안에 다시 쓰인다.
    # 옛 .pyc 가 남아 있으면 고친 코드 대신 이전 코드로 테스트가 돈다.
    ws = Workspace(tmp_path)
    test = "from add import add\n\ndef test_add():\n    assert add(1, 2) == 3\n"
    ws.write_files({"add.py": "def add(a, b):\n    return a - b\n", "test_add.py": test})
    assert not ws.run("python -m pytest -q -p no:cacheprovider").ok
    ws.write_files({"add.py": "def add(a, b):\n    return a + b\n"})
    assert ws.run("python -m pytest -q -p no:cacheprovider").ok


def test_fork_copies_files_and_keeps_diff_base(tmp_path):
    ws = Workspace(tmp_path / "a")
    ws.write_files({"x.py": "1\n"})
    ws.write_files({"x.py": "2\n"})
    other = ws.fork(tmp_path / "b")
    assert other.read_all() == {"x.py": "2\n"}
    assert other.diff() == ws.diff() and "-1" in other.diff()
    other.write_files({"x.py": "3\n"})
    assert ws.read_all() == {"x.py": "2\n"}  # 원본은 그대로


def test_run_survives_undecodable_output(tmp_path):
    ws = Workspace(tmp_path / "ws")
    ws.write_files({"a.py": "import sys\nsys.stdout.buffer.write(b'\\xff ok')\n"})
    r = ws.run("python a.py")
    assert r.ok and "ok" in r.output
