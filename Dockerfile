FROM python:3.12.16-slim-trixie

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates ffmpeg fonts-dejavu-core libsdl2-2.0-0 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt requirements-translation.txt /tmp/wayfinder/
RUN python -m pip install --no-cache-dir -r /tmp/wayfinder/requirements.txt -r /tmp/wayfinder/requirements-translation.txt

WORKDIR /app
USER 10001:10001
ENTRYPOINT ["python", "-B", "-m", "pocket_wayfinder"]
