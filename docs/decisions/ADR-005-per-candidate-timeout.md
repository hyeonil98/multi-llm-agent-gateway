# ADR-005: 응답 대기 시간을 별칭·후보마다 정할 수 있게 한다

- 날짜: 2026-12-21
- 상태: 채택

## 맥락
응답 대기 시간은 `resilience.timeout_seconds` 하나뿐이었고, 실제 설정은 180초였다.
Gemini 3.8 Flash가 과부하로 응답하지 않던 날, `docs` 별칭은 180초를 기다린 끝에 504를 냈다.
다음 후보인 claude-haiku는 2초면 답하는데도 사용자는 3분을 기다린 셈이다. ([측정 기록](../measurements/2026-12-21_real-provider-smoke.md))

그렇다고 전역 값을 줄일 수는 없다. Claude로 긴 코드를 만드는 `dev` 별칭은 정상일 때도 수십 초가 걸린다.

## 선택지
1. 전역 값을 줄인다. 느리지만 정상인 응답까지 끊긴다.
2. 제공사마다 값을 둔다. 같은 제공사라도 요약과 코드 생성은 걸리는 시간이 다르다.
3. 별칭과 후보마다 값을 둘 수 있게 한다.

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

- 후보 값이 가장 우선이고, 없으면 별칭 값, 그것도 없으면 `resilience.timeout_seconds`를 쓴다.
- 일반 호출은 응답 전체에, 스트리밍은 첫 청크까지에 적용한다. 기존 전역 값과 같은 규칙이다.
- 전역 값보다 길게 잡으면 시작할 때 설정 오류를 낸다. 어댑터의 HTTP 클라이언트가 전역 값에서 먼저 끊어 버려 효과가 없기 때문이다.
- 값은 `config.py`의 `Target`과 `ModelRoute`에서 읽어 `routing/router.py`의 `Candidate`로 넘기고, `routing/fallback.py`의 `FallbackExecutor._timeout()`이 쓴다.

### 어디에 거는가
느리거나 불안정하고, **뒤에 다른 후보가 있는** 후보에만 건다.
후보가 하나뿐인 별칭에 걸면 실패만 빨라진다. 코드 생성용 Claude처럼 원래 오래 걸리는 후보에 걸면 정상 응답이 끊긴다.

## 결과 (측정으로 확인한 것)
- 임시 별칭(Gemini 3초 → Claude)은 일반 호출 4.2초, 스트리밍 3.6초 만에 Claude로 답했다. 시도 기록은 `timeout, success`.
- `docs`(Gemini 45초 → Claude)는 세 번 중 두 번을 45.9초에 폴백했다. 전에는 180초 뒤에 504가 났던 경우다. 나머지 한 번은 Gemini가 503을 내서 6.4초에 폴백했다.
- `tests/test_fallback.py`에서 후보 값이 전역 값보다 우선하는지와 스트리밍 첫 청크를, `tests/test_config.py`에서 우선순위와 범위 검증을 확인한다.

## 한계
- 고정 값이라 제공사 상태가 바뀌어도 따라가지 않는다. P95 같은 지연 분포를 보고 자동으로 정하는 방식은 만들지 않았다.
- 우리가 기다리기를 그만둬도 제공사는 요청을 계속 처리할 수 있다. 그만큼 토큰 비용이 나갈 수 있다.
