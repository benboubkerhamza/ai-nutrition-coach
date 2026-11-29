# Production image for the Streamlit app (one container, one process).
# Build:  docker build -t nutrition-coach .
# Run:    docker run -p 8501:8501 --env-file .env nutrition-coach
FROM python:3.15-slim

# No .pyc files, logs printed immediately (not buffered), no pip cache in the image.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    STREAMLIT_SERVER_HEADLESS=true \
    STREAMLIT_SERVER_ADDRESS=0.0.0.0 \
    STREAMLIT_SERVER_PORT=8501 \
    STREAMLIT_BROWSER_GATHER_USAGE_STATS=false

WORKDIR /app

# Dependencies first: this layer is cached and only rebuilt when the lock file changes.
COPY requirements.lock .
RUN pip install -r requirements.lock

# Then the code (changes often, cheap layer).
COPY app/ app/
COPY data/ data/
COPY frontend/ frontend/

# Never run as root inside the container.
RUN useradd --create-home --uid 10001 appuser
USER appuser

EXPOSE 8501

# The host (or docker ps) can tell whether the app is really answering.
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8501/_stcore/health', timeout=4)"

CMD ["streamlit", "run", "frontend/streamlit_app.py"]
