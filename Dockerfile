FROM python:3.13-slim
WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir ".[all]" && useradd --system conn && mkdir -p /etc/conn
USER conn
ENV CONN_CONFIG=/etc/conn/conn.yaml PYTHONUNBUFFERED=1
EXPOSE 8090
HEALTHCHECK CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8090/healthz')"
CMD ["conn", "serve"]
