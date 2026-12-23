FROM docker.io/library/python:3.12-slim AS audio
RUN pip install --no-cache-dir ziglang==0.14.1
WORKDIR /build
COPY app/pcm-arm.c build-pcm.sh ./
RUN sh build-pcm.sh

FROM docker.io/library/debian:trixie-slim
RUN apt-get update && apt-get install -y --no-install-recommends tini \
    python3 python3-venv adb libqmi-glib5 alsa-utils iproute2 ca-certificates tzdata \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt /app/requirements.txt
RUN python3 -m venv /opt/venv && /opt/venv/bin/pip install --no-cache-dir -r /app/requirements.txt
COPY app /app/app
COPY --from=audio /build/pcm-arm /app/app/pcm-arm
COPY web /app/web
RUN mkdir -p /app/assets && python3 app/tone.py && chmod -R a+rX /app/app /app/web /app/assets
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 TZ=Etc/UTC
EXPOSE 5000
RUN /usr/bin/tini --version
ENTRYPOINT ["/usr/bin/tini","--"]
CMD ["/opt/venv/bin/python3", "-u", "/app/app/supervisor.py"]
