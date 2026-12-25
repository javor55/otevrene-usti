# The town portal: web + API + MCP (`petka serve`) and section jobs (`petka update`).
FROM python:3.13-slim

RUN apt-get update \
 && apt-get install -y --no-install-recommends poppler-utils ca-certificates fonts-liberation postgresql-client-17 \
 && rm -rf /var/lib/apt/lists/*
COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /usr/local/bin/uv
# cuts the town's base map out of Protomaps (`petka mapa stahnout`)
COPY --from=protomaps/go-pmtiles:v1.31.2 /go-pmtiles /usr/local/bin/pmtiles

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH=/opt/venv/bin:$PATH PYTHONUNBUFFERED=1
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src ./src
COPY config ./config
COPY migrations ./migrations
# codelists every town needs
COPY data/rozpocet ./data/rozpocet
# reviewed data of one town, if it has some; a volume (DATA_DIR) is filled from it. The image has none by
# default. The original portal: docker build --build-arg DATA=priklady/pardubice .
ARG DATA=data/rozpocet
COPY ${DATA} ./${DATA}
RUN uv sync --frozen --no-dev

USER 65534:65534
EXPOSE 8080
CMD ["petka", "serve", "--port", "8080"]
