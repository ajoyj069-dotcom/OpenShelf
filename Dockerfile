FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DATA_DIR=/data
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg ca-certificates gosu && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
COPY static ./static
RUN mkdir -p /data/downloads && useradd --create-home --uid 10001 appuser && chown -R appuser:appuser /app /data
EXPOSE 8000
# Railway mounts the persistent volume after the image is built, hiding image-time ownership.
# Prepare the mounted directories as root, then drop privileges before starting the app.
CMD ["sh","-c","mkdir -p \"$DATA_DIR/downloads\" && chown appuser:appuser \"$DATA_DIR\" \"$DATA_DIR/downloads\" && exec gosu appuser uvicorn app.main:app --host 0.0.0.0 --port \"${PORT:-8000}\""]
