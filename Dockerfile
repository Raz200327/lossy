FROM python:3.12-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
COPY requirements.txt .
RUN python -m pip install --no-cache-dir -r requirements.txt \
    && groupadd --gid 10001 lossy \
    && useradd --uid 10001 --gid lossy --no-create-home lossy \
    && mkdir -p /data/weights && chown -R lossy:lossy /data
COPY server/ ./server/
ENV WEIGHTS_DIR=/data/weights
USER 10001:10001
EXPOSE 8000
CMD ["python","-m","uvicorn","server.main:app","--host","0.0.0.0","--port","8000","--no-proxy-headers","--no-access-log"]

FROM base AS tests
USER root
COPY client/ ./client/
COPY tests/ ./tests/
RUN python -m pip install --no-cache-dir ./client pytest==9.2.0
USER 10001:10001
CMD ["python","-m","pytest","-q","-p","no:cacheprovider","tests/test_platform.py"]

FROM base AS production
