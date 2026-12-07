# Mahalaxmi Agro Services: Python (Reflex) app.
#
# The JavaScript bundle is built here, while the image is built (the build machine has plenty of
# memory). At start-up serve.py only points the bundle at the site address and runs the Python
# backend, so the app fits on a small 512 MB host.
FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN apt-get update \
    && apt-get install -y --no-install-recommends curl unzip ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .
RUN reflex export --frontend-only --no-zip \
    && test -d .web/build/client \
    && rm -rf .web/node_modules/.cache

ENV PORT=8000
EXPOSE 8000
CMD ["python", "serve.py"]
