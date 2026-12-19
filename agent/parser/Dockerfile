FROM python:3.12-alpine

ENV PYTHONDONTWRITEBYTECODE=1
WORKDIR /parser

COPY wheels/ /wheels/
RUN pip install --no-cache-dir --no-index --find-links=/wheels pypdf==7.4.0

RUN apk add --no-cache \
    poppler-utils \
    tesseract-ocr \
    tesseract-ocr-data-eng

COPY parser.py /parser/parser.py
USER 65534:65534

ENTRYPOINT ["python", "/parser/parser.py"]
