FROM python:3.12-slim

# Needed by the Git capability's tools (app/tools/git/) -- python:3.12-slim
# doesn't include it.
RUN apt-get update && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /srv/app

COPY pyproject.toml ./
COPY app ./app
COPY config ./config

RUN pip install --no-cache-dir .[dev]

COPY tests ./tests

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--reload"]
