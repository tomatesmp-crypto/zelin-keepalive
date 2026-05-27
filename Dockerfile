FROM python:3.11-slim

# Minimal image for keep-alive ping service
LABEL description="Zelin Keep-Alive - pings HF Spaces to prevent sleeping"

WORKDIR /app

# Install only what's needed
RUN pip install --no-cache-dir fastapi uvicorn httpx

COPY app.py .

ENV PORT=7860
ENV PING_INTERVAL=300
ENV PING_TIMEOUT=30
ENV STAGGER_DELAY=30
ENV MAX_RETRIES=3

EXPOSE 7860

HEALTHCHECK --interval=60s --timeout=10s --start-period=30s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:7860/health')" || exit 1

CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "7860", "--log-level", "info"]
