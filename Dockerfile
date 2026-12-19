FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
WORKDIR /app/src
ENV PYTHONUNBUFFERED=1 FLASK_PORT=8080 FIREBASE_CREDENTIALS_PATH=/app/secrets/serviceAccountKey.json
# The Firebase key arrives as a secret (FIREBASE_KEY_JSON) and is written to a file at start-up.
CMD ["sh", "-c", "mkdir -p /app/secrets && printf '%s' \"$FIREBASE_KEY_JSON\" > /app/secrets/serviceAccountKey.json && python web_only.py"]
