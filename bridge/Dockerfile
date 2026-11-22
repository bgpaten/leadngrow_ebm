# leadngrow-bridge (FastAPI). Build from the REPO ROOT so the skills are included:
#   docker build -f bridge/Dockerfile -t leadngrow-bridge .
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

COPY bridge/requirements.txt bridge/requirements.txt
RUN pip install --no-cache-dir -r bridge/requirements.txt

COPY bridge/ bridge/
COPY hermes-profile/skills/ hermes-profile/skills/

# SQLite db + uploaded originals live here (mount a volume)
RUN mkdir -p /app/bridge/data && useradd --create-home --uid 10001 bridge && chown -R bridge /app/bridge/data
USER bridge

EXPOSE 8090
CMD ["python", "-m", "uvicorn", "bridge.app:app", "--host", "0.0.0.0", "--port", "8090"]
