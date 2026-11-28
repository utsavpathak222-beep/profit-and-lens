FROM python:3.12-slim

# Fonts: Latin serif/sans/mono, Devanagari for bilingual headers, a handwriting-style face for cheques.
RUN apt-get update && apt-get install -y --no-install-recommends \
        make libatomic1 fonts-liberation2 fonts-noto-core fonts-dejavu-core fonts-comic-neue \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    && python -m playwright install --with-deps chromium

COPY . .
# Default: verify everything offline (unit tests, checker self-test, small fresh build, replay scoring).
CMD ["make", "verify"]
