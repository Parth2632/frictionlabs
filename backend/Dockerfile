FROM python:3.11-slim

WORKDIR /app

# Editable install: dependencies are baked into the image, and the code comes from the
# bind-mounted /app in dev (so --reload sees edits) or from COPY below when deployed.
COPY pyproject.toml requirements.lock ./
COPY app ./app
RUN pip install --no-cache-dir -c requirements.lock -e .

# Only the worker drives a browser; the API image stays small. Set INSTALL_BROWSER=1 to add
# Chromium and its system libraries.
ARG INSTALL_BROWSER=0
# libatomic1: Playwright's bundled Node will not even start without it on the slim image.
RUN if [ "$INSTALL_BROWSER" = "1" ]; then \
      apt-get update && apt-get install -y --no-install-recommends libatomic1 \
      && python -m playwright install --with-deps chromium \
      && rm -rf /var/lib/apt/lists/*; \
    fi

COPY alembic.ini ./

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
