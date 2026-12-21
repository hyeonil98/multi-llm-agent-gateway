# ADR-005: 응답 대기 시간을 별칭·후보마다 정할 수 있게 한다

- 날짜: 2026-12-21
- 상태: 채택

## 맥락
응답 대기 시간은 `resilience.timeout_seconds` 하나(실제 설정 180초)뿐이었다.
Gemini 3.8 Flash 가 과부하로 응답하지 않자 `docs` 별칭은 180초를 기다린 뒤 504 를 냈다.
다음 후보(claude-haiku)는 2초면 답하는데도 사용자는 3분을 기다렸다 ([측정 기록](../measurements/2026-12-21_real-provider-smoke.md)).

전역 값을 줄이면 해결되지 않는다. Claude 로 긴 코드를 생성하는 `dev` 별칭은 정상 응답에도 수십 초가 걸린다.

## 선택지
1. 전역 값을 줄인다 — 느리지만 정상인 응답까지 끊긴다.
2. 제공사마다 값을 둔다 — 같은 제공사라도 별칭에 따라 기대 시간이 다르다 (요약 vs 코드 생성).
3. **별칭과 후보마다 값을 둘 수 있게 한다.**

## 결정
3번.

```yaml
models:
  docs:
    timeout_seconds: 60          # 별칭 전체 (선택)
    primary: { provider: gemini, model: gemini-3.8-flash, timeout_seconds: 45 }  # 후보 하나 (선택)
    fallbacks:
      - { provider: claude, model: claude-haiku-5-5 }
```

- 우선순위: 후보 값 > 별칭 값 > `resilience.timeout_seconds`
- 일반 호출은 응답 전체, 스트리밍은 첫 청크까지에 적용한다 (기존 전역 값과 같은 규칙).
- 전역 값보다 길게 잡으면 **시작 시 설정 오류**로 막는다. 어댑터의 HTTP 클라이언트가 전역 값으로 끊기 때문에 효과가 없어서다.
- 구현: `Target.timeout_seconds`, `ModelRoute.timeout_seconds` (`config.py`) → `Candidate.timeout_seconds` (`routing/router.py`) → `FallbackExecutor._timeout()` (`routing/fallback.py`)

### 어디에 거는가
**뒤에 다른 후보가 있고, 느리거나 불안정한 후보**에만 건다.
- 단독 별칭(후보 하나)에 걸면 실패가 빨라질 뿐 얻는 게 없다.
- 긴 생성이 정상인 후보(코드 생성용 Claude)에 걸면 정상 응답이 끊긴다.

## 결과 (측정으로 확인한 것)
- 임시 별칭 (Gemini 3초 → Claude): 일반 4.2초, 스트리밍 3.6초에 Claude 로 응답. 시도 기록 `timeout, success`
- `docs` (Gemini 45초 → Claude): 3번 중 2번 45.9초에 폴백 성공 (이전: 180초 후 504). 1번은 Gemini 503 으로 6.4초에 폴백
- 테스트: `tests/test_fallback.py` (후보 값이 전역 값보다 우선, 스트리밍 첫 청크), `tests/test_config.py` (우선순위, 범위 검증)

## 한계
- 고정 값이라 제공사 상태가 바뀌어도 따라가지 않는다. 지연 분포(P95 등)를 보고 자동으로 정하는 방식은 하지 않았다.
- 타임아웃이 난 요청도 제공사 쪽에서는 계속 처리될 수 있다 (토큰 비용이 나갈 수 있음).
