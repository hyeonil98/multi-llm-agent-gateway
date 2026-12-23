"""작업 폴더 관리.

- 개발자 출력에서 파일을 꺼내 작업 폴더에 쓴다 (경로 탈출 방지)
- 리뷰어에게 보여줄 파일 목록과 diff 를 만든다
- 테스트 명령을 실행한다

개발자에게 요구하는 출력 형식:
    === FILE: src/app.py ===
    (파일 전체 내용)
    === END FILE ===
파일 전체를 받는 이유: 부분 패치는 모델이 줄 번호나 문맥을 틀리게 내는 경우가 많아 적용이 자주 실패한다.
"""

from __future__ import annotations

import difflib
import os
import re
import shlex
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

_FILE_BLOCK = re.compile(r"^=== FILE: (?P<path>.+?) ===\n(?P<body>.*?)^=== END FILE ===",
                         re.S | re.M)
_FILE_HEADER = re.compile(r"^=== FILE: ", re.M)
_OPEN_FENCE = re.compile(r"```[\w+-]*")
# 코드 블록이나 === 로 시작하고 끝나는 것이 정상일 수 있는 문서 파일
_TEXT_SUFFIXES = {".md", ".markdown", ".rst", ".txt"}
SKIP_DIRS = {".git", "__pycache__", ".pytest_cache", ".venv", "node_modules", "_eval_tests"}


class UnsafePath(ValueError):
    pass


def _strip_leftovers(path: str, body: str) -> str:
    """모델이 파일 내용의 맨 앞뒤에 섞어 낸 코드 블록 표시(```)와 구분선(===)을 지운다.

    그대로 저장하면 코드가 맞아도 SyntaxError 가 난다. 지울 것이 없으면 내용을 그대로 돌려준다.
    """
    if not body.strip() or Path(path).suffix.lower() in _TEXT_SUFFIXES:
        return body
    lines = body.strip().split("\n")
    start, end = 0, len(lines)
    if _OPEN_FENCE.fullmatch(lines[0].strip()):
        start = 1
    while end > start and lines[end - 1].strip() in ("```", "===", ""):
        end -= 1
    if (start, end) == (0, len(lines)):
        return body
    return "\n".join(lines[start:end]) + "\n"


def parse_files(text: str) -> dict[str, str]:
    files = ((m.group("path").strip(), m.group("body")) for m in _FILE_BLOCK.finditer(text))
    return {path: _strip_leftovers(path, body) for path, body in files}


def lost_blocks(text: str) -> int:
    """시작 표시는 있는데 끝 표시가 없어 파일로 꺼내지 못한 블록 수."""
    return len(_FILE_HEADER.findall(text)) - len(_FILE_BLOCK.findall(text))


@dataclass
class TestRun:
    __test__ = False  # pytest 가 테스트 클래스로 착각하지 않게
    ok: bool
    exit_code: int
    output: str


class Workspace:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self._previous: dict[str, str] = {}

    def _safe(self, rel: str) -> Path:
        p = (self.root / rel).resolve()
        if p != self.root and self.root not in p.parents:
            raise UnsafePath(f"path escapes workspace: {rel}")
        return p

    def write_files(self, files: dict[str, str]) -> list[str]:
        self._previous = self.read_all()
        for rel, content in files.items():
            p = self._safe(rel)
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(content, encoding="utf-8")
        return sorted(files)

    def fork(self, dest: str | Path) -> "Workspace":
        """지금 파일들을 dest 로 복사한 새 작업 폴더. 다음 diff 가 같은 기준으로 나오도록 직전 상태도 넘긴다.

        평가에서 1회차 개발 결과 하나를 두 모드가 나눠 쓰는 데 쓴다.
        """
        dest = Path(dest).resolve()
        if dest.exists():
            raise FileExistsError(dest)
        shutil.copytree(self.root, dest, ignore=shutil.ignore_patterns(*SKIP_DIRS))
        ws = Workspace(dest)
        ws._previous = dict(self._previous)
        return ws

    def read_all(self, max_bytes: int = 200_000) -> dict[str, str]:
        out: dict[str, str] = {}
        total = 0
        for p in sorted(self.root.rglob("*")):
            if not p.is_file() or any(part in SKIP_DIRS for part in p.relative_to(self.root).parts):
                continue
            try:
                text = p.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            total += len(text)
            if total > max_bytes:
                break
            out[p.relative_to(self.root).as_posix()] = text
        return out

    def render(self, files: dict[str, str] | None = None) -> str:
        files = self.read_all() if files is None else files
        if not files:
            return "(empty workspace)"
        return "\n".join(f"=== FILE: {k} ===\n{v}\n=== END FILE ===" for k, v in files.items())

    def diff(self) -> str:
        """마지막 write_files 이전과 지금의 차이."""
        now = self.read_all()
        chunks: list[str] = []
        for path in sorted(set(self._previous) | set(now)):
            a, b = self._previous.get(path, ""), now.get(path, "")
            if a != b:
                chunks.extend(difflib.unified_diff(a.splitlines(True), b.splitlines(True),
                                                   f"a/{path}", f"b/{path}"))
        return "".join(chunks) or "(no changes)"

    def run(self, command: str, timeout: float = 120) -> TestRun:
        argv = shlex.split(command)
        if argv and argv[0] in ("python", "python3"):
            argv[0] = sys.executable  # 지금 가상환경의 파이썬으로 (Windows 에서 python3 가 없을 때도)
        # .pyc 를 남기지 않는다. 수정 단계가 같은 크기의 파일을 1초 안에 다시 쓰면
        # 파이썬이 파일 시각(초 단위)과 크기만 보고 옛 .pyc 를 재사용해서, 고친 코드 대신
        # 이전 코드로 테스트가 돈다.
        env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "PYTHONIOENCODING": "utf-8"}
        try:
            proc = subprocess.run(argv, cwd=self.root, capture_output=True,
                                  text=True, encoding="utf-8", errors="replace",  # 깨진 바이트가 나와도 멈추지 않게
                                  timeout=timeout, env=env)
        except subprocess.TimeoutExpired:
            return TestRun(False, -1, f"timeout after {timeout}s")
        except FileNotFoundError as e:
            return TestRun(False, -1, str(e))
        out = (proc.stdout + proc.stderr)[-6000:]  # 프롬프트가 너무 길어지지 않게 끝부분만
        return TestRun(proc.returncode == 0, proc.returncode, out)
