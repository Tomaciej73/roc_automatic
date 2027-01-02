FROM python:3.15-slim AS base
WORKDIR /opt/roc
ENV PYTHONPATH=src PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
COPY requirements.txt .
RUN --mount=type=secret,id=pip-ca,target=/run/secrets/ca if [ -s /run/secrets/ca ]; then export PIP_CERT=/run/secrets/ca; fi; python -m pip install --disable-pip-version-check --no-cache-dir -r requirements.txt

FROM base AS verify
COPY requirements-dev.txt .
RUN --mount=type=secret,id=pip-ca,target=/run/secrets/ca if [ -s /run/secrets/ca ]; then export PIP_CERT=/run/secrets/ca; fi; python -m pip install --disable-pip-version-check --no-cache-dir -r requirements-dev.txt
COPY pyproject.toml VERSION ./
COPY konta konta
COPY src src
COPY tests tests
RUN ruff check src tests && ruff format --check src tests && pytest -q

FROM base AS runtime
COPY src src
COPY VERSION .
ARG VERSION
# Numer z .env nie może opisywać innego kodu. Dopuszczamy latest i dopisek wydania wstępnego.
RUN if [ -n "$VERSION" ] && [ "$VERSION" != latest ] && [ "${VERSION%%-pre.*}" != "$(cat VERSION)" ]; then echo "ROC_VERSION=$VERSION, a kod ma wersję $(cat VERSION). Wykonaj git pull i popraw .env." >&2; exit 1; fi
RUN if [ -n "$VERSION" ] && [ "$VERSION" != latest ]; then printf '%s\n' "$VERSION" > VERSION; fi
RUN chmod -R a+rX src VERSION
USER 10001:10001
HEALTHCHECK --interval=15s --timeout=5s --start-period=15s --retries=3 CMD ["python","-m","rocbot.health"]
CMD ["python","-m","rocbot"]
# Odcisk kodu źródłowego. Po nim init.d poznaje, że obraz trzeba zbudować od nowa.
ARG SOURCE
LABEL rocbot.source="$SOURCE"
