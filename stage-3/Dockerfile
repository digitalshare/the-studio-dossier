FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Every runtime dependency, WebRouter and its provider SDKs included, is installed here at
# build time; at run time the service needs no network except the provider endpoints.
COPY requirements.txt constraints.txt ./
RUN pip install -r requirements.txt -c constraints.txt

COPY dossier ./dossier

ENV PORT=8080
EXPOSE 8080
CMD ["python", "-m", "dossier"]
