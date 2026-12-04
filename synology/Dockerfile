FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    FIXER_BIND_HOST=127.0.0.1 \
    FIXER_PORT=8830 \
    FIXER_DATA_DIR=/app-data

WORKDIR /app
COPY pyproject.toml ./
COPY fixer ./fixer
RUN pip install --no-cache-dir .

VOLUME ["/app-data"]
EXPOSE 8830
CMD ["fixer", "serve"]
