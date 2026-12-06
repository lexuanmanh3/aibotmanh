# Pass an official Python 3.14 Debian image approved by immutable digest.
# No default tag: selecting/reviewing the base image is an explicit setup gate.
ARG PYTHON_BASE_IMAGE
FROM ${PYTHON_BASE_IMAGE}
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DB_PATH=/app/data/workspace.db
COPY requirements-linux.lock.txt requirements-oauth.lock.txt requirements-postgres.lock.txt /app/
RUN python -m pip --isolated install --no-cache-dir --index-url https://pypi.org/simple --require-hashes --only-binary=:all: -r /app/requirements-linux.lock.txt -r /app/requirements-postgres.lock.txt \
    && groupadd --gid 10001 aibotmanh \
    && useradd --uid 10001 --gid 10001 --no-create-home aibotmanh \
    && mkdir -p /app/data && chown 10001:10001 /app/data
COPY --chown=10001:10001 aibotmanh /app/aibotmanh
COPY --chown=10001:10001 scripts /app/scripts
COPY --chown=10001:10001 app.py index.html /app/
COPY --chown=10001:10001 web /app/web
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/ready',timeout=3)"
CMD ["python", "-m", "uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000"]
