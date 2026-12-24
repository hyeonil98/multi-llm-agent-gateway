# 게이트웨이 이미지. 빌드 컨텍스트는 저장소 루트 (docker compose 가 ..  로 지정)
FROM python:3.12.16-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# 의존성 먼저 설치해서 코드만 바뀌었을 때 레이어 캐시를 재사용한다
COPY pyproject.toml ./
COPY src ./src
RUN pip install .

COPY config ./config

# root 가 아닌 사용자로 실행
RUN useradd --create-home --uid 1000 app
USER app

EXPOSE 8000
ENV GATEWAY_CONFIG=config/gateway.yaml
CMD ["uvicorn", "gateway.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
