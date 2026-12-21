"""공통 설정. src 레이아웃이라 설치 없이 테스트할 때 src 를 import 경로에 넣는다.

TODO: 가짜 provider(지연/429/5xx 를 마음대로 내는) 픽스처 추가 (fallback 테스트 때)
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))  # tests/helpers.py
