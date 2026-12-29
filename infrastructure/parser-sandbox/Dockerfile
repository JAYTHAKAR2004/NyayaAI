# Reproducible hardened non-root OCR + PDF/DOCX parser sandbox image (M2-04 OD-05 / C-24 / OD-07 / OD-11).
# Contains NO database drivers, NO Redis client, NO FastAPI, NO crypto keys, and NO .env.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    OMP_THREAD_LIMIT=1 \
    LC_ALL=C.UTF-8 \
    LANG=C.UTF-8

RUN apt-get -o Acquire::http::Pipeline-Depth=0 -o Acquire::Retries=5 update \
    && ( \
        apt-get -o Acquire::http::Pipeline-Depth=0 -o Acquire::Retries=5 install -y --no-install-recommends \
            tesseract-ocr \
            tesseract-ocr-eng \
            tesseract-ocr-hin \
            tesseract-ocr-guj \
            poppler-utils \
        || apt-get -o Acquire::http::Pipeline-Depth=0 -o Acquire::http::No-Cache=true -o Acquire::Retries=5 install -y --no-install-recommends --fix-missing \
            tesseract-ocr \
            tesseract-ocr-eng \
            tesseract-ocr-hin \
            tesseract-ocr-guj \
            poppler-utils \
    ) \
    && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir pypdf==7.2.0 Pillow==11.1.0

RUN groupadd --gid 10001 parser \
    && useradd --uid 10001 --gid 10001 --no-create-home --shell /usr/sbin/nologin parser

WORKDIR /app
COPY --chown=root:root backend/app/services/document_parser.py /app/document_parser.py
COPY --chown=root:root infrastructure/parser-sandbox/sidecar_server.py /app/sidecar_server.py
RUN chmod 0444 /app/document_parser.py /app/sidecar_server.py

USER 10001:10001

ENTRYPOINT ["python", "-I", "/app/document_parser.py"]
