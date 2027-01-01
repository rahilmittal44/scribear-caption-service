FROM python:3.12-slim@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/* \
    && install -d -o 65534 -g 65534 /data/jobs
# yt-dlp caches YouTube's player code here, in a home the worker user can write.
ENV HOME=/tmp
COPY requirements.txt .
RUN pip install --no-cache-dir --only-binary=:all: --no-deps -r requirements.txt && pip check
COPY manage.py ./manage.py
COPY scribear ./scribear
COPY api ./api
COPY captioning ./captioning
USER 65534:65534
EXPOSE 8000
CMD ["sh", "-c", "python manage.py migrate --noinput && exec gunicorn --bind 0.0.0.0:8000 scribear.wsgi:application"]
