FROM python:3.12-slim-bookworm@sha256:632b142d1919e68b62ff253ce73cec78dc0ea7ae7809f096f50e36311ac3d0b2
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /srv
COPY requirements-linux-py312.lock .
RUN pip install --no-cache-dir --only-binary=:all: --require-hashes -r requirements-linux-py312.lock && pip check
COPY app ./app
USER 10001:10001
CMD ["python","-m","app"]
