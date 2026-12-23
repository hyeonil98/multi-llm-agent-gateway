"""공통 설정. src 레이아웃이라 설치 없이 테스트할 때 src 를 import 경로에 넣는다."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))  # tests/helpers.py
