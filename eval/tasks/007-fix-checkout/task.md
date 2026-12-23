작업 폴더의 `shop` 패키지는 장바구니 금액 계산기입니다. 기존 테스트(`tests/test_cart.py`)는 통과하지만,
아래 명세와 다르게 동작하는 곳이 여러 군데 있습니다. 명세를 모두 만족하도록 고치세요.

- 공개 이름(`to_money`, `Item`, `Cart`, `PercentOff`, `BuyXGetY`, `AmountOff`, `Receipt`, `checkout`)과
  인자, 모듈 위치(`shop/money.py`, `shop/catalog.py`, `shop/cart.py`, `shop/pricing.py`)는 바꾸지 마세요.
- 바꾼 파일은 전체 내용으로 출력하세요. 표준 라이브러리만 사용하세요.

## 명세

### 금액 (`shop/money.py`)
- `to_money(x) -> Decimal`: `int`, `str`, `Decimal` 을 받아 소수점 2자리 `Decimal` 로 만든다.
  반올림은 **사사오입**(`ROUND_HALF_UP`): `to_money("0.125") == Decimal("0.13")`, `to_money("2.675") == Decimal("2.68")`
- `float` 이나 `bool`, 그 밖의 타입은 `TypeError` (부동소수 오차를 막기 위해)
- 숫자로 읽을 수 없는 문자열(`"abc"`)이나 무한대·NaN 은 `ValueError`
- 이 패키지에서 금액을 2자리로 맞추는 모든 반올림은 사사오입이다

### 상품 (`shop/catalog.py`)
- `Item(sku, name, unit_price, category)`: `category` 는 `"food"`, `"general"`, `"book"` 중 하나, 아니면 `ValueError`.
  `unit_price` 는 `to_money` 로 변환해서 저장하고, 음수면 `ValueError`

### 장바구니 (`shop/cart.py`)
- `add(item, qty=1)`: `qty` 는 1 이상의 `int` (`bool` 제외), 아니면 `ValueError`. 이미 있는 sku 를 다시 넣으면 **수량이 더해진다**
- `remove(sku, qty=None)`: 없는 sku 는 `KeyError`. `qty=None` 이면 그 줄을 통째로 뺀다.
  `qty` 가 1 이상의 `int` 가 아니면 `ValueError`, 담긴 수량보다 많으면 `ValueError` (아무것도 바꾸지 않음).
  수량이 0 이 되면 그 줄이 없어진다 (`lines()` 에 나오지 않음)
- `quantity(sku) -> int`: 담긴 수량 (없으면 0)
- `lines() -> list[tuple[Item, int]]`: 처음 넣은 순서대로

### 쿠폰 (`shop/pricing.py`)
- `PercentOff(category, percent)`: 그 분류 상품을 `percent`% 할인. `0 < percent <= 100` 아니면 `ValueError`.
  같은 분류에 여러 장이면 **합치지 않고 가장 큰 하나만** 적용
- `BuyXGetY(sku, x, y)`: 그 상품을 `x + y` 개 살 때마다 `y` 개 무료. 무료 수량 = `(수량 // (x + y)) * y`.
  `x`, `y` 가 1 미만이면 `ValueError`. 같은 sku 에 여러 장이면 무료 수량이 가장 많은 하나만
- `AmountOff(amount, min_subtotal=0)`: 장바구니 전체에서 `amount` 를 뺀다. `amount <= 0` 이면 `ValueError`.
  **상품 할인(아래 2·3단계)을 뺀 금액**이 `min_subtotal` 이상일 때만 쓸 수 있다.
  쓸 수 있는 것이 여러 장이면 금액이 가장 큰 하나만. 상품 할인 뒤 금액보다 크게 뺄 수는 없다 (음수 금지)
- 그 밖의 객체가 쿠폰으로 오면 `TypeError`

### 계산 `checkout(cart, coupons=(), tax_rates=None) -> Receipt`
상품 줄마다:
1. 줄 금액 = 단가 × 수량
2. `BuyXGetY` 무료 수량만큼 단가를 뺀다
3. 남은 금액에 `PercentOff` 를 적용한다. 할인액은 줄마다 2자리로 반올림
4. 세금 = (3까지 적용한 줄 금액) × 분류 세율, 줄마다 2자리로 반올림. 세금은 `AmountOff` 의 영향을 받지 않는다

그다음 장바구니 전체에 `AmountOff` 를 적용한다.

- 세율 기본값: `food` 0, `general` 0.08, `book` 0.05. `tax_rates` 를 주면 그 dict(분류 → 세율)를 쓰고, 없는 분류는 세율 0
- `Receipt` 필드 (금액은 모두 2자리 `Decimal`):
  - `lines`: 줄마다 `(sku, 수량, 3까지 적용한 줄 금액)`, 장바구니 순서대로
  - `subtotal`: 1단계 줄 금액의 합
  - `discount`: 상품 할인(2·3단계)의 합 + 적용된 `AmountOff`
  - `tax`: 줄 세금의 합
  - `total` = `subtotal - discount + tax`
