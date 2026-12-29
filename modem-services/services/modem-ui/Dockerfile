FROM docker.io/library/python:3.12-slim

# Ookla publishes signed APT metadata; let APT select the current stable CLI.
ARG WITH_SPEEDTEST=false
RUN set -eux; \
    apt-get update; \
    apt-get install -y --no-install-recommends mawk util-linux dbus-bin tzdata modemmanager libqmi-utils iproute2 curl ca-certificates gnupg; \
    if [ "$WITH_SPEEDTEST" = true ]; then \
    curl -fsSL --retry 3 https://packagecloud.io/ookla/speedtest-cli/gpgkey -o /tmp/ookla-speedtest.asc; \
    gpg --batch --dearmor -o /usr/share/keyrings/ookla-speedtest-cli.gpg /tmp/ookla-speedtest.asc; \
    . /etc/os-release; \
    printf 'deb [signed-by=/usr/share/keyrings/ookla-speedtest-cli.gpg] https://packagecloud.io/ookla/speedtest-cli/debian/ %s main\n' "$VERSION_CODENAME" > /etc/apt/sources.list.d/ookla-speedtest-cli.list; \
    apt-get update; \
    apt-get install -y --no-install-recommends speedtest; \
    rm -f /tmp/ookla-speedtest.asc; \
    fi; \
    rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY services/modem-ui/requirements.txt .
RUN pip install --no-cache-dir --timeout 120 --retries 10 -r requirements.txt

COPY services/modem-ui/*.py ./
COPY services/modem-ui/layers-arm ./layers-arm
COPY services/sms-service/scripts/sms_ims.py services/sms-service/scripts/qmi_nodes.py ./
COPY services/modem-ui/static/ ./static/
RUN mkdir -p /app/data && chmod a+r /app/*.py && chmod -R a+rX /app/static

EXPOSE 8900
CMD ["uvicorn", "main:app", "--host", "127.0.0.1", "--port", "8900", "--proxy-headers", "--forwarded-allow-ips", "127.0.0.1", "--no-access-log"]
