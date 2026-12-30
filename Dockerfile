FROM python:3.13-slim
WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir ".[all]" && useradd --system conn && mkdir -p /etc/conn
# the commit it was built from, for the menu (docker build --build-arg COMMIT=$(git rev-parse HEAD))
ARG COMMIT=
USER conn
ENV CONN_CONFIG=/etc/conn/conn.yaml PYTHONUNBUFFERED=1 CONN_COMMIT=$COMMIT
EXPOSE 8090
# asks the port that conn.yaml or CONN_PORT sets
HEALTHCHECK CMD python -c "import urllib.request; from conn.settings import load_config; urllib.request.urlopen(f'http://127.0.0.1:{load_config().http.port}/healthz')"
CMD ["conn", "serve"]
