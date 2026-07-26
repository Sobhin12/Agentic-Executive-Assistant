FROM python:3.11-slim

# System deps needed by sounddevice/soundfile even if running in text mode
# (libportaudio2/libsndfile1), kept small.
RUN apt-get update && apt-get install -y --no-install-recommends \
    libportaudio2 \
    libsndfile1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

RUN mkdir -p data logs

# Since this is all API calls (Groq + Deepgram + Google), the container
# itself is lightweight — no model weights to bundle.
ENV PYTHONUNBUFFERED=1

EXPOSE 8000 8501

# Same image serves both services in docker-compose.yml — the "api"
# service uses this default CMD, the "streamlit" service overrides it.
# The CLI is still available too: `docker compose run api python main.py`.
CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]
