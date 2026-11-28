FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Every runtime dependency, WebRouter and its provider SDKs included, is installed here at
# build time; at run time the service needs no network except the provider endpoints.
# libatomic1: the Node driver bundled in the Playwright client needs it on slim images. No
# browser is downloaded: kernel sessions are remote, reached over CDP.
RUN apt-get update && apt-get install -y --no-install-recommends libatomic1 \
    && rm -rf /var/lib/apt/lists/*
COPY requirements.txt constraints.txt ./
RUN pip install -r requirements.txt -c constraints.txt

COPY dossier ./dossier

# State is kept on the container's own filesystem (no volume): it survives a restart of
# this container, and a new container starts empty.
ENV PORT=8080 \
    DOSSIER_DATA_DIR=/app/data
EXPOSE 8080
CMD ["python", "-m", "dossier"]
