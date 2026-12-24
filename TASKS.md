# TASKS

게이트웨이 작업 목록. 마지막 갱신: 2026-12-24

**갱신 규칙**
- 끝난 일은 날짜와 함께 "완료"로 옮기고, 새로 찾은 일은 "할 일"에 적는다.
- 항목마다 관련 문서(ADR, 측정 기록, 코드)를 링크한다. 관련 문서가 없으면 만들고 링크한다.
  - 설계 결정 → [docs/decisions/](docs/decisions/) (ADR, 양식: [ADR-000](docs/decisions/ADR-000-template.md))
  - 측정·점검 결과 → [docs/measurements/](docs/measurements/) (`YYYY-MM-DD_주제.md`)
  - 제공사 동작 차이 → [docs/provider-notes.md](docs/provider-notes.md)
  - 보안 점검·운영 원칙 → [docs/security.md](docs/security.md)
  - 모듈 설명 → `docs/study/` 학습서 (개인 노트라 저장소에 올리지 않음. 여기서는 링크하지 않는다)

## 할 일

### 우선
- [ ] **GitHub 이메일 설정 확인** (GitHub 웹에서 직접)
  - Settings → Emails에서 "Keep my email addresses private"와 "Block command line pushes that expose my email"을 켠다. 커밋에 개인 이메일이 다시 들어가는 것을 막아 준다.
  - 관련: [보안 점검에서 남긴 것](docs/security.md#2026-12-21--첫-공개push-전-점검)

### 보통
- [ ] **검수 비교의 지표 다시 정하기**
  - 013~019도 1회차에 21번 모두 통과해 숨은 테스트 통과율로는 차이를 볼 수 없다. 모델이 직접 쓴 테스트는 21건 중 12건에서 실패했다.
  - 남은 일: 검수 뒤에 이 테스트가 맞게 고쳐지는지, 맞던 코드를 망치는지를 재는 방법과 판정 기준을 평가 절차에 먼저 적고 비교한다(유료).
  - 관련: [019 기록의 해석](docs/measurements/2026-12-24_145810_agent-eval.md#해석), [평가 절차](docs/eval-protocol.md)
- [ ] **Gemini 가격 바꾸기 (2027-01-01)**
  - 입력 0.75 → 1.50, 출력 3.75 → 7.50. `config/gateway.yaml`과 예시 설정을 둘 다 고친다.
  - 관련: [제공사별 가격](docs/provider-notes.md#가격), [config/gateway.example.yaml](config/gateway.example.yaml)
- [ ] **로컬 vLLM 후보 정리**
  - `default`와 `cheap`에 `CHANGE_ME_local_model`이 남아 있다. vLLM 서버가 없으면 후보에서 빠지지만, 켜면 404가 난다.
  - 관련: [config/gateway.example.yaml](config/gateway.example.yaml), [ADR-004](docs/decisions/ADR-004-model-not-found-fallback.md)
- [ ] **중복 테스트 별칭 정리**
  - 모델 이름을 바꾼 뒤로 `gpt-test`와 `gpt55-test`, `gemini-test`와 `gemini38-test`가 같은 모델을 가리킨다.
  - 관련: [제공사별 주의 사항](docs/provider-notes.md)

- [ ] **평소 에이전트 설정의 출력 한도 확인**
  - `agent.example.yaml`의 개발·검수 `max_tokens`는 16384다. 평가에서 이 한도에 답이 잘린 적이 있고, 32768에서도 한 번 잘렸다. 올릴 때는 게이트웨이의 응답 대기 시간과 `max_output_tokens`도 함께 맞춘다.
  - 관련: [평가 절차, 변경 이력](docs/eval-protocol.md#변경-이력), [ADR-008의 한계](docs/decisions/ADR-008-request-limits.md#한계)

### 검토
- [ ] **스트리밍에서 `x-gateway-attempts` 헤더가 비는 것**
  - 첫 후보가 바로 성공하면 빈 값이 온다. 의도한 동작인지 확인하고, 고치거나 문서에 적는다.
  - 관련: [재점검 기록의 발견](docs/measurements/2026-12-24_gemini-recheck.md#발견), [chat.py](src/gateway/api/chat.py)
- [ ] **실제 연결 점검 정기화**
  - 모델 폐기나 파라미터 변경은 가짜 제공사 테스트로 잡을 수 없다(2026-12-21에 두 건). 점검 스크립트로 만들지 생각해 본다.
  - 관련: [측정 기록의 해석](docs/measurements/2026-12-21_real-provider-smoke.md#해석)
- [ ] **게이트웨이 이미지의 Python 패키지 고정**
  - `pip install .`로 설치해서 빌드할 때마다 버전이 달라질 수 있다. `uv.lock`을 쓰도록 바꾼다.
  - 관련: [deploy/Dockerfile](deploy/Dockerfile), [보안 점검 2026-12-24](docs/security.md#2026-12-24--남긴-것-정리)
- [ ] **이미 공개된 첫 커밋(2026-12-16)의 작성자 이메일**
  - 바꾸려면 강제 push로 공개 기록을 다시 써야 해서 그대로 두기로 했다.
  - 관련: [docs/security.md](docs/security.md)
- [ ] **`drop_params`로 뺀 사실을 클라이언트에 알릴지**
  - 지금은 조용히 뺀다. `x-gateway-dropped-params` 같은 헤더를 검토한다.
  - 관련: [ADR-006의 한계](docs/decisions/ADR-006-drop-params.md#한계)
- [ ] **Gemini가 `temperature`·`top_p`를 받는지 확인**
  - 2026-12-21에는 503만 와서 확인하지 못했다. 거절하면 `drop_params`에 추가한다.
  - 관련: [ADR-006](docs/decisions/ADR-006-drop-params.md), [제공사별 주의 사항의 Gemini](docs/provider-notes.md#google-gemini)
- [ ] **타임아웃 자동 조정**
  - 지금은 고정 값이다. 지연 분포(P95)를 보고 정하는 방식은 아직 만들지 않았다.
  - 관련: [ADR-005의 한계](docs/decisions/ADR-005-per-candidate-timeout.md#한계)

## 완료

### 2026-12-24
- [x] **실제 제공사 소량 부하 테스트**: 동시 1·4·8, 144건 모두 성공, $0.34. 429가 없어 한도 감소와 폴백은 확인되지 않음
  - 측정: [2026-12-24 부하 테스트](docs/measurements/2026-12-24_151053_live-load.md), 코드: [live_load.py](scripts/live_load.py), [gateway.live.yaml](config/gateway.live.yaml)
- [x] **과제 019 추가, 013~019 1회차 실행**: 21번 모두 통과($3.80). 실패하는 과제가 없어 규칙대로 두 방식 비교는 하지 않음
  - 기록: [013~018](docs/measurements/2026-12-24_142429_agent-eval.md), [019](docs/measurements/2026-12-24_145810_agent-eval.md), 과제: [019](eval/tasks/019-multi-currency/task.md)
- [x] **외부에 열 때 필요한 제한**: 인증을 켜면 `/healthz`를 뺀 모든 경로가 잠김. 본문 20MB 상한(413), 출력 토큰 상한 설정(400)
  - 결정: [ADR-008](docs/decisions/ADR-008-request-limits.md), 문서: [API](docs/api.md), [보안](docs/security.md)
  - 코드: [limits.py](src/gateway/limits.py), [main.py](src/gateway/main.py), [chat.py](src/gateway/api/chat.py)
  - 테스트: [test_api.py](tests/test_api.py)
- [x] **Docker 이미지 버전 고정**: 고정한 이미지로 띄워 가짜 제공사 요청 283건 모두 성공. vLLM은 띄워 보지 않음
  - 관련: [docker-compose.yml](deploy/docker-compose.yml), [보안 점검 2026-12-24](docs/security.md#2026-12-24--남긴-것-정리)
- [x] **평가에 1회차만 돌리는 옵션 추가 (`--first-only`)**: 과제 고르기 규칙을 실행 전에 적음. 첫 실행에서 답이 잘려 `max_tokens`를 32768로 올림
  - 코드: [run_eval.py](eval/run_eval.py), 테스트: [test_run_eval.py](tests/test_run_eval.py)
  - 절차: [평가 절차, 변경 이력](docs/eval-protocol.md#변경-이력)
- [x] **어려운 평가 과제 6개 추가 (013~018)**: 정규식, 스프레드시트, 비동기 캐시, 트랜잭션 저장소 버그 수정, 반복 일정, 병합 셀 표
  - 참고 풀이에 흔한 실수 42개를 하나씩 넣어 숨은 테스트가 잡는지 확인했다. 놓친 것 중 빈틈이던 하나는 테스트를 추가했고, 나머지 셋은 결과가 같거나 명세가 정하지 않은 입력이다
  - 관련: [과제 목록](eval/tasks/README.md), [평가 절차, 변경 이력](docs/eval-protocol.md#변경-이력)
- [x] **평가 기록 보완**: 검수 지적의 내용, 형식이 틀린 답의 원문, 중단된 이유를 실행 기록에 남김. 끝 표시가 없어 버려진 파일도 기록함
  - 코드: [orchestrator.py](src/coding_agent/orchestrator.py), [tracelog.py](src/coding_agent/tracelog.py)
  - 테스트: [test_orchestrator.py](tests/agent/test_orchestrator.py)
  - 관련: [보안 점검의 운영 원칙](docs/security.md)
- [x] **평가에서 찾은 버그 두 개 수정**: 파일 앞뒤에 섞인 코드 블록 표시와 `===`를 지움(문서 파일은 제외). 에이전트가 중단된 실행은 절차대로 실패로 셈
  - 코드: [workspace.py](src/coding_agent/workspace.py) `parse_files`, [run_eval.py](eval/run_eval.py)
  - 테스트: [test_workspace.py](tests/agent/test_workspace.py), [test_run_eval.py](tests/test_run_eval.py) (172 → 183)
  - 관련: [평가 기록의 해석](docs/measurements/2026-12-24_020047_agent-eval.md#해석), [평가 절차, 변경 이력](docs/eval-protocol.md#변경-이력)
- [x] **GitHub Actions, 라이선스, AI 사용 표기**: push할 때마다 Python 3.11과 3.13에서 ruff와 테스트를 돌림. MIT 라이선스 추가, README에 AI 도구를 쓴 범위를 적음
  - 관련: [ci.yml](.github/workflows/ci.yml), [LICENSE](LICENSE), [README 개발](README.md#개발)
- [x] **문서 문체 교정**: 띄어 쓴 조사, 줄표, 명사로 끊은 문장을 정리하고 ADR과 측정 기록의 해석을 다시 씀. 숫자와 판정, 모델에 주는 프롬프트·과제는 그대로
  - 관련: [docs/decisions/](docs/decisions/), [docs/measurements/](docs/measurements/)
- [x] **Grafana 대시보드 캡처**: Docker Compose를 처음으로 실행해 확인. 4,494건 모두 성공, 폴백 195건. 서킷 패널 축(0~100 → 0~2)과 수집 간격(5초) 수정
  - 측정: [docs/measurements/2026-12-24_grafana-dashboard.md](docs/measurements/2026-12-24_grafana-dashboard.md), [README 측정 결과](README.md#측정-결과)
  - 코드: [scripts/dashboard_load.py](scripts/dashboard_load.py), [gateway.json](deploy/grafana/dashboards/gateway.json)
- [x] **README 간결하게 정리**: 293줄에서 절반 이하로. 엔드포인트·헤더·에러 처리·지표 표는 문서로 옮김
  - 문서: [docs/api.md](docs/api.md)
- [x] **README를 코드와 대조**: 503·529의 한도 감소, 401·403 폴백, 서킷 값 순서, Gemini 재점검 결과를 바로잡음. 빠른 시작의 curl 예제가 Windows에서 한글이 깨져 400이 나던 것도 수정
  - 근거: [base.py](src/gateway/providers/base.py), [metrics.py](src/gateway/observability/metrics.py)
- [x] **과제 007~012 평가 다시 실행**: 판정 "차이 없음" (roles 11/12, single 12/12), 비용 $6.09. roles가 토큰은 0.72배, 비용은 1.34배. 1회차 실패는 모두 출력 형식 문제
  - 기록: [docs/measurements/2026-12-24_020047_agent-eval.md](docs/measurements/2026-12-24_020047_agent-eval.md), [README 코딩 에이전트](README.md#코딩-에이전트)
- [x] **검수·개발 응답 `max_tokens` 잘림 대응**: 16384로 올린 뒤 85번 호출에서 잘림 0건
  - 관련: [평가 기록, 실행 조건](docs/measurements/2026-12-24_020047_agent-eval.md#실행-조건)
- [x] **평가 실행 전 점검**: 결과를 망치거나 돈을 낭비할 문제 5개 수정: 평가 중 다른 모델로 폴백, 긴 검수가 180초에 끊김, 깨진 출력에 평가 전체가 죽음, 중단 시 결과 유실, 비용 상한 없음
  - 절차: [평가 절차, 6. 실행 절차](docs/eval-protocol.md#6-실행-절차), [변경 이력](docs/eval-protocol.md#변경-이력)
  - 설정: [gateway.eval.yaml](config/gateway.eval.yaml), [agent.eval.yaml](config/agent.eval.yaml)
  - 테스트: [test_run_eval.py](tests/test_run_eval.py) (신규, 모델 호출 없이 평가 전체 흐름 확인), [test_workspace.py](tests/agent/test_workspace.py)
- [x] **`pricing` 채우기, 평가 결과에 비용 추가**: Claude·GPT·Gemini 공식 가격 입력. 실제 호출 3번으로 비용 헤더가 토큰 수 × 가격과 일치함을 확인. 평가 결과표에 비용 칸이 없던 것도 추가
  - 가격과 한계: [제공사별 주의 사항, 가격](docs/provider-notes.md#가격), 절차: [평가 절차, 변경 이력](docs/eval-protocol.md#변경-이력)
  - 코드: [run_eval.py](eval/run_eval.py), 지난 실행 비용: [평가 기록 (중단), 비용](docs/measurements/2026-12-23_164654_agent-eval-aborted.md#비용-2026-12-24-에-사후-계산)
- [x] **Gemini 3.8 Flash 불안정 대응 결정**: 새 키로 재점검, 7번 모두 성공(1.7~5.9초). `docs`는 Gemini 우선·45초 타임아웃 유지. 빨라진 원인은 확인 못 함
  - 측정: [2026-12-24 재점검](docs/measurements/2026-12-24_gemini-recheck.md), 근거: [ADR-005](docs/decisions/ADR-005-per-candidate-timeout.md)
- [x] **README 개편**: 결과와 빠른 시작을 앞으로 옮기고, "왜 만들었나"를 직접 겪은 상황으로 작성. 없는 워크플로를 가리키던 CI 배지 삭제
  - 관련: [README 왜 만들었나](README.md#왜-만들었나), [examples/](examples/)
- [x] **결제 오류도 폴백**: 402와 크레딧 소진 메시지(400·429)를 `BillingError`로 분리. 전에는 402·400이 `BadRequest`라 다음 후보가 있어도 바로 실패했다. AIMD·서킷에는 반영하지 않음
  - 결정: [ADR-007](docs/decisions/ADR-007-billing-error-fallback.md), [ADR-003](docs/decisions/ADR-003-error-classification.md) 분류 표, [제공사별 주의 사항](docs/provider-notes.md)
  - 코드: [base.py](src/gateway/providers/base.py), [fallback.py](src/gateway/routing/fallback.py)
  - 테스트: [test_providers_base.py](tests/test_providers_base.py), [test_fallback.py](tests/test_fallback.py)

### 2026-12-23
- [x] **평가 과제를 더 어렵게**: hard 과제 6개 추가 (007 여러 파일 버그 수정, 012 기존 코드에 기능 추가, 008~011 긴 명세). 기존 코드는 `starter/`로 작업 폴더에 복사
  - 과제: [과제 형식](eval/tasks/README.md), 007~012 폴더
  - 테스트: [test_eval_tasks.py](tests/test_eval_tasks.py)에서 starter는 숨은 테스트 실패, 기존 테스트는 starter·참고 구현 모두 통과하는지 확인
  - 절차: [평가 절차, 3. 과제 기준](docs/eval-protocol.md#3-과제-기준), [변경 이력](docs/eval-protocol.md#변경-이력)
- [x] **1회차 개발 결과를 두 모드가 공유**: 과제×반복마다 1회차를 한 번만 하고 작업 폴더를 복사해 모드별로 검수·수정. 1회차 통과(검수 전 기준선)와 검수로 살림/망침을 함께 보고
  - 절차: [평가 절차, 5. 1회차 공유](docs/eval-protocol.md#5-1회차-공유-2026-12-23-부터)
  - 코드: [orchestrator.py](src/coding_agent/orchestrator.py) `develop_first`/`refine`, [workspace.py](src/coding_agent/workspace.py) `fork`, [run_eval.py](eval/run_eval.py) (`--no-docs`)
  - 테스트: [test_orchestrator.py](tests/agent/test_orchestrator.py), [test_workspace.py](tests/agent/test_workspace.py)
- [x] **테스트가 옛 `.pyc`로 도는 문제**: 수정 단계가 같은 크기 파일을 1초 안에 다시 쓰면 고치기 전 코드로 테스트됨. 작업 폴더 테스트에 `PYTHONDONTWRITEBYTECODE=1`
  - 코드: [workspace.py](src/coding_agent/workspace.py), 테스트: [test_workspace.py](tests/agent/test_workspace.py)
- [x] **새 과제 첫 평가 (중단)**: 4/12에서 멈춤, 판정 없음. 끝난 7건 모두 통과, 1회차 실패 1건은 두 모드 모두 살림. roles가 같은 출발점에서 더 오래 돎
  - 기록: [docs/measurements/2026-12-23_164654_agent-eval-aborted.md](docs/measurements/2026-12-23_164654_agent-eval-aborted.md)

### 2026-12-21
전체 기록: [측정 기록 2026-12-21 실제 제공사 연결 점검](docs/measurements/2026-12-21_real-provider-smoke.md)

- [x] **평가 기준·판정 절차**: 질문·지표·판정 규칙을 실행 전에 고정. 스크립트가 끝나면 자동 판정 (무효/참고용/구분 불가/우세/차이 없음)
  - 절차: [docs/eval-protocol.md](docs/eval-protocol.md)
  - 코드: [eval_criteria.py](src/coding_agent/eval_criteria.py), [run_eval.py](eval/run_eval.py) (토큰·시간·난이도·인프라/에이전트 중단 구분·`--repeat`·판정), [orchestrator.py](src/coding_agent/orchestrator.py) (토큰 집계)
  - 과제: 003~006 추가 (medium 2, hard 2), 모든 과제에 `meta.yaml`·`reference/` 추가, [과제 형식](eval/tasks/README.md)
  - 테스트: [test_eval_criteria.py](tests/test_eval_criteria.py), [test_eval_tasks.py](tests/test_eval_tasks.py) (참고 구현으로 숨은 테스트 검증) (116 → 139)
- [x] **절차 첫 적용 평가**: 과제 6개 × 2모드. 둘 다 6/6 → **구분 불가**. 토큰 차이(0.56배)는 1회차 무작위성 때문으로 판단
  - 기록: [docs/measurements/2026-12-21_220840_agent-eval.md](docs/measurements/2026-12-21_220840_agent-eval.md)
  - 관련: [README 측정 결과](README.md#측정-결과)
- [x] **코딩 에이전트 평가**: roles vs single, 과제 2개. 둘 다 숨은 테스트 100%, 과제당 지적 0.5 vs 2.5, 폴백 2회(문서 단계 Gemini). README 측정 결과 표 채움
  - 기록: [docs/measurements/2026-12-21_215229_agent-eval.md](docs/measurements/2026-12-21_215229_agent-eval.md)
  - 관련: [README 측정 결과](README.md#측정-결과)
- [x] **`temperature`·`top_p` 400 대응 (`drop_params`)**: 평가 첫 실행이 개발 단계 첫 호출에서 멈춤. Claude Sonnet 5.5·GPT-5.5 모두 기본값이 아닌 샘플링 파라미터 거절. 제공사 설정으로 그 제공사에만 빼고 보냄
  - 결정: [ADR-006](docs/decisions/ADR-006-drop-params.md)
  - 코드: [config.py](src/gateway/config.py) `drop_params`, [routing/fallback.py](src/gateway/routing/fallback.py) `ProviderRuntime.prepare()`, [main.py](src/gateway/main.py)
  - 설정: [config/gateway.example.yaml](config/gateway.example.yaml) (claude, gpt)
  - 테스트: [test_fallback.py](tests/test_fallback.py), [test_config.py](tests/test_config.py) (112 → 116)
  - 문서: [제공사별 주의 사항](docs/provider-notes.md), [README 설계 결정](README.md#동작-방식)
- [x] **README 결과 갱신**: §4에 부하 테스트 숫자와 해석, 실제 제공사 점검 결과, 실제 연결에서만 드러난 문제 3가지와 대응(ADR 링크). §2 비교 항목을 실제 측정 모드에 맞춤
  - 관련: [README 측정 결과](README.md#측정-결과), [측정 기록](docs/measurements/2026-12-21_real-provider-smoke.md)
- [x] **GitHub push**: `e8919b7..66ed414` (17개, 작성자 noreply). `docs/study/`는 올라가지 않음 (의도)
  - 관련: [보안 점검 2026-12-21](docs/security.md#2026-12-21--첫-공개push-전-점검)
- [x] **push 전 보안 점검과 수정**: 기록 전체에 비밀 정보·개인정보 없음, 의존성 취약점 없음. Docker 포트가 모든 네트워크에 열려 인증 없이 제공사 키를 쓸 수 있던 문제 수정
  - 기록: [docs/security.md](docs/security.md)
  - 수정: [deploy/docker-compose.yml](deploy/docker-compose.yml) 포트 `127.0.0.1` 제한, [.dockerignore](.dockerignore), [main.py](src/gateway/main.py) 인증 꺼짐 경고, [README 실행 방법](README.md#실행과-설정) 경고 2개
  - 테스트: [test_api.py](tests/test_api.py) (110 → 112)
- [x] **커밋 작성자 이메일을 GitHub noreply 주소로 변경**: push 전 커밋 전부 (날짜는 그대로). 저장소 설정 `user.email`도 noreply로
  - 관련: [docs/security.md](docs/security.md)
- [x] **가짜 제공사로 전체 점검**: lint, 테스트 96개, 엔드포인트(상태·모델 목록·채팅·스트리밍·오류·지표), 부하 테스트(AIMD+폴백 성공률 100%, P95 693ms)
  - 관련: [측정 기록 §1](docs/measurements/2026-12-21_real-provider-smoke.md#1-가짜-제공사-점검), [config/gateway.fake.yaml](config/gateway.fake.yaml)
- [x] **pytest-asyncio 사용 중단 경고 제거**: `asyncio_default_fixture_loop_scope = "function"`
  - 관련: [pyproject.toml](pyproject.toml)
- [x] **폐기된 모델 이름 교체**: `gpt-5` → `gpt-5.5`, `gemini-2.5-pro` → `gemini-3.8-flash` (`config/gateway.yaml`, git 대상 아님)
  - 관련: [제공사별 주의 사항](docs/provider-notes.md)
- [x] **404 폴백**: 404(모델 없음)는 다음 후보로. 서킷·AIMD에는 반영 안 함. 400/422는 그대로 즉시 실패
  - 결정: [ADR-004](docs/decisions/ADR-004-model-not-found-fallback.md), [ADR-003](docs/decisions/ADR-003-error-classification.md) 분류표 갱신
  - 코드: [providers/base.py](src/gateway/providers/base.py) `ModelNotFound`, [routing/fallback.py](src/gateway/routing/fallback.py) `model_not_found`
  - 테스트: [test_fallback.py](tests/test_fallback.py), [test_providers_base.py](tests/test_providers_base.py)
- [x] **별칭·후보별 타임아웃**: `timeout_seconds` (후보 > 별칭 > 전역). 전역보다 길면 시작 시 오류. `docs`의 Gemini에 45초 적용 → 180초 후 504 대신 Claude로 폴백
  - 결정: [ADR-005](docs/decisions/ADR-005-per-candidate-timeout.md)
  - 코드: [config.py](src/gateway/config.py), [routing/router.py](src/gateway/routing/router.py), [routing/fallback.py](src/gateway/routing/fallback.py), [main.py](src/gateway/main.py)
  - 설정 예시: [config/gateway.example.yaml](config/gateway.example.yaml)
  - 테스트: [test_fallback.py](tests/test_fallback.py), [test_config.py](tests/test_config.py)
- [x] **GPT `max_tokens` 400 오류 수정**: 최신 OpenAI 모델은 `max_completion_tokens`만 받음. GPT 어댑터가 바꿔 보냄 (vLLM은 `max_tokens` 유지)
  - 코드: [providers/gpt.py](src/gateway/providers/gpt.py)
  - 테스트: [test_providers_openai_compat.py](tests/test_providers_openai_compat.py)
  - 문서: [제공사별 주의 사항, OpenAI](docs/provider-notes.md#openai-gpt)
- [x] **실제 제공사 호출 확인**: Claude·GPT 정상(일반·스트리밍). 404·타임아웃·503 폴백, 서킷 OPEN 동작 확인. Gemini는 불안정 (위 "할 일")
  - 관련: [측정 기록 §3](docs/measurements/2026-12-21_real-provider-smoke.md#3-수정-후-다시-확인)
- [x] **문서 갱신**: README 결정 항목(404 폴백, 타임아웃)·측정 링크·구조, ADR-003, 새 문서 4개(ADR-004, ADR-005, 측정 기록, 제공사별 주의 사항)
  - 관련: [README.md](README.md#동작-방식)
- [x] 테스트 96개 → 110개, lint 통과
- [x] **커밋 정리 (로컬)**: 미커밋 상태였던 프로젝트 전체를 모듈 단위 11개 + 오늘 작업 4개, 총 15개 커밋으로 나눔. 커밋마다 그 시점 파일만으로 ruff·pytest 통과 확인 (테스트 29 → 110)
  - 오늘 작업은 "실제 점검에서 발견 → 결정(ADR) → 수정" 순서가 기록에 남도록 따로 커밋
  - `.gitignore`에 `*.egg-info/` 추가, 학습서(`docs/study/`) 링크는 공개 문서에서 제거
