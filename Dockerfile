FROM python:3.15-slim AS base
WORKDIR /opt/roc
ENV PYTHONPATH=src PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
COPY requirements.txt .
RUN --mount=type=secret,id=pip-ca,target=/run/secrets/ca if [ -s /run/secrets/ca ]; then export PIP_CERT=/run/secrets/ca; fi; python -m pip install --disable-pip-version-check --no-cache-dir -r requirements.txt

FROM base AS verify
COPY requirements-dev.txt .
RUN --mount=type=secret,id=pip-ca,target=/run/secrets/ca if [ -s /run/secrets/ca ]; then export PIP_CERT=/run/secrets/ca; fi; python -m pip install --disable-pip-version-check --no-cache-dir -r requirements-dev.txt
COPY pyproject.toml ACC.example.ini VERSION ./
COPY src src
COPY tests tests
RUN ruff check src tests && ruff format --check src tests && pytest -q

FROM base AS runtime
COPY src src
COPY VERSION .
ARG VERSION
RUN if [ -n "$VERSION" ]; then printf '%s\n' "$VERSION" > VERSION; fi
RUN chmod -R a+rX src VERSION
USER 10001:10001
HEALTHCHECK --interval=15s --timeout=5s --start-period=15s --retries=3 CMD ["python","-m","rocbot.health"]
CMD ["python","-m","rocbot"]
