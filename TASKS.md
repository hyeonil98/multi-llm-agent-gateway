# TASKS

게이트웨이 작업 목록. 마지막 갱신: 2026-12-21

**갱신 규칙**
- 끝난 일은 날짜와 함께 "완료"로 옮기고, 새로 찾은 일은 "할 일"에 적는다.
- 항목마다 관련 문서(ADR, 측정 기록, 코드)를 링크한다. 관련 문서가 없으면 만들고 링크한다.
  - 설계 결정 → [docs/decisions/](docs/decisions/) (ADR, 양식: [ADR-000](docs/decisions/ADR-000-template.md))
  - 측정·점검 결과 → [docs/measurements/](docs/measurements/) (`YYYY-MM-DD_주제.md`)
  - 제공사 동작 차이 → [docs/provider-notes.md](docs/provider-notes.md)
  - 모듈 설명 → `docs/study/` 학습서 (개인 노트라 저장소에 올리지 않음. 여기서는 링크하지 않는다)

## 할 일

### 우선
- [ ] **GitHub 에 push** — 커밋 16개가 로컬에만 있음 (2026-12-18 설정 커밋 + 2026-12-21 정리 15개, `origin/master` 보다 앞섬). 공개 전 확인할 것:
  - 커밋 작성자 이메일이 공개됨 (원하면 GitHub noreply 주소로 변경)
  - `docs/study/` 는 `.gitignore` 대상이라 올라가지 않음 (의도)
- [ ] **Gemini 3.8 Flash 불안정 대응 결정** — 2026-12-21 내내 시간 초과·503 반복 (Google 쪽 문제, 직접 호출해도 같음)
  - 선택지: `docs` 첫 후보를 Claude 로 바꾸기 / 타임아웃 45초 → 20~30초 / 그대로 두고 지켜보기
  - 정상 응답도 17~88초가 걸려서 20초 밑으로 내리면 정상 응답까지 끊길 수 있음
  - 근거: [측정 기록](docs/measurements/2026-12-21_real-provider-smoke.md#gemini-38-flash-무응답-원인-확인), [제공사별 주의 사항](docs/provider-notes.md#google-gemini), [ADR-005](docs/decisions/ADR-005-per-candidate-timeout.md)

### 보통
- [ ] **`pricing` 채우기** (`config/gateway.yaml`) — 비어 있어 비용이 "알 수 없음"(`gateway_cost_unknown_total`)으로 집계됨. 공식 가격표 기준으로 claude / gpt / gemini 모델 가격 입력
  - 관련: [README 결정 — 가격표에 없는 모델](README.md#3-결정)
- [ ] **로컬 vLLM 후보 정리** — `default`, `cheap` 에 `CHANGE_ME_local_model` 이 남아 있음. vLLM 서버가 없으면 provider 가 꺼져 후보에서 빠지지만, 켜면 404 가 남
  - 관련: [config/gateway.example.yaml](config/gateway.example.yaml), [ADR-004](docs/decisions/ADR-004-model-not-found-fallback.md)
- [ ] **중복 테스트 별칭 정리** — 모델 이름 변경 후 `gpt-test` = `gpt55-test`, `gemini-test` = `gemini38-test` 가 같은 모델
  - 관련: [제공사별 주의 사항](docs/provider-notes.md)

### 검토
- [ ] **크레딧 부족 429 를 별도로 분류할지** — OpenAI 는 크레딧이 없어도 429 를 줘서 AIMD 가 한도를 줄이고 서킷 실패로 셈. 실제로는 과부하가 아니라 계정 문제(AuthError 와 비슷)
  - 관련: [ADR-003](docs/decisions/ADR-003-error-classification.md), [제공사별 주의 사항](docs/provider-notes.md#openai-gpt), `src/gateway/providers/base.py`
- [ ] **실제 제공사로 소량 부하 테스트** — 지금 [scripts/loadtest.py](scripts/loadtest.py) 는 가짜 제공사만 씀. 비용이 드니 요청 수를 작게
  - 관련: [docs/measurements/](docs/measurements/)
- [ ] **실제 연결 점검 정기화** — 모델 폐기·파라미터 변경은 가짜 제공사 테스트로 못 잡음 (2026-12-21 두 건). 점검 스크립트로 만들지 검토
  - 관련: [측정 기록 해석](docs/measurements/2026-12-21_real-provider-smoke.md#해석)
- [ ] **타임아웃 자동 조정** — 지금은 고정 값. 지연 분포(P95)를 보고 정하는 방식은 하지 않음
  - 관련: [ADR-005 한계](docs/decisions/ADR-005-per-candidate-timeout.md#한계)

## 완료

### 2026-12-21
전체 기록: [측정 기록 2026-12-21 실제 제공사 연결 점검](docs/measurements/2026-12-21_real-provider-smoke.md)

- [x] **가짜 제공사로 전체 점검** — lint, 테스트 96개, 엔드포인트(상태·모델 목록·채팅·스트리밍·오류·지표), 부하 테스트(AIMD+폴백 성공률 100%, P95 693ms)
  - 관련: [측정 기록 §1](docs/measurements/2026-12-21_real-provider-smoke.md#1-가짜-제공사-점검), [config/gateway.fake.yaml](config/gateway.fake.yaml)
- [x] **pytest-asyncio 사용 중단 경고 제거** — `asyncio_default_fixture_loop_scope = "function"`
  - 관련: [pyproject.toml](pyproject.toml)
- [x] **폐기된 모델 이름 교체** — `gpt-5` → `gpt-5.5`, `gemini-2.5-pro` → `gemini-3.8-flash` (`config/gateway.yaml`, git 대상 아님)
  - 관련: [제공사별 주의 사항](docs/provider-notes.md)
- [x] **404 폴백** — 404(모델 없음)는 다음 후보로. 서킷·AIMD 에는 반영 안 함. 400/422 는 그대로 즉시 실패
  - 결정: [ADR-004](docs/decisions/ADR-004-model-not-found-fallback.md) (신규), [ADR-003](docs/decisions/ADR-003-error-classification.md) 분류표 갱신
  - 코드: [providers/base.py](src/gateway/providers/base.py) `ModelNotFound`, [routing/fallback.py](src/gateway/routing/fallback.py) `model_not_found`
  - 테스트: [test_fallback.py](tests/test_fallback.py), [test_providers_base.py](tests/test_providers_base.py)
- [x] **별칭·후보별 타임아웃** — `timeout_seconds` (후보 > 별칭 > 전역). 전역보다 길면 시작 시 오류. `docs` 의 Gemini 에 45초 적용 → 180초 후 504 대신 Claude 로 폴백
  - 결정: [ADR-005](docs/decisions/ADR-005-per-candidate-timeout.md) (신규)
  - 코드: [config.py](src/gateway/config.py), [routing/router.py](src/gateway/routing/router.py), [routing/fallback.py](src/gateway/routing/fallback.py), [main.py](src/gateway/main.py)
  - 설정 예시: [config/gateway.example.yaml](config/gateway.example.yaml)
  - 테스트: [test_fallback.py](tests/test_fallback.py), [test_config.py](tests/test_config.py)
- [x] **GPT `max_tokens` 400 오류 수정** — 최신 OpenAI 모델은 `max_completion_tokens` 만 받음. GPT 어댑터가 바꿔 보냄 (vLLM 은 `max_tokens` 유지)
  - 코드: [providers/gpt.py](src/gateway/providers/gpt.py)
  - 테스트: [test_providers_openai_compat.py](tests/test_providers_openai_compat.py)
  - 문서: [제공사별 주의 사항 — OpenAI](docs/provider-notes.md#openai-gpt) (신규)
- [x] **실제 제공사 호출 확인** — Claude·GPT 정상(일반·스트리밍). 404·타임아웃·503 폴백, 서킷 OPEN 동작 확인. Gemini 는 불안정 (위 "할 일")
  - 관련: [측정 기록 §3](docs/measurements/2026-12-21_real-provider-smoke.md#3-수정-후-다시-확인)
- [x] **문서 갱신** — README 결정 항목(404 폴백, 타임아웃)·측정 링크·구조, ADR-003, 새 문서 4개(ADR-004, ADR-005, 측정 기록, 제공사별 주의 사항)
  - 관련: [README.md](README.md#3-결정)
- [x] 테스트 96개 → 110개, lint 통과
- [x] **커밋 정리 (로컬)** — 미커밋 상태였던 프로젝트 전체를 모듈 단위 11개 + 오늘 작업 4개, 총 15개 커밋으로 나눔. 커밋마다 그 시점 파일만으로 ruff·pytest 통과 확인 (테스트 29 → 110)
  - 오늘 작업은 "실제 점검에서 발견 → 결정(ADR) → 수정" 순서가 기록에 남도록 따로 커밋
  - `.gitignore` 에 `*.egg-info/` 추가, 학습서(`docs/study/`) 링크는 공개 문서에서 제거
