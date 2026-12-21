"""작업 폴더: 파일 블록 파싱, 경로 탈출 차단, diff, 명령 실행."""

import pytest

from coding_agent.workspace import UnsafePath, Workspace, parse_files


def test_parse_files():
    text = "설명\n=== FILE: a.py ===\nx = 1\n=== END FILE ===\n=== FILE: pkg/b.py ===\ny = 2\n=== END FILE ===\n"
    assert parse_files(text) == {"a.py": "x = 1\n", "pkg/b.py": "y = 2\n"}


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
