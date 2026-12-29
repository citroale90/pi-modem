FROM docker.io/library/debian:trixie-slim
RUN apt-get update && apt-get install -y --no-install-recommends \
    modemmanager libqmi-utils python3 bash coreutils util-linux psmisc grep sed gawk procps ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && rm -f /lib/systemd/system/modemmanager.service /etc/init.d/modemmanager
COPY scripts/*.sh scripts/sms_ims.py scripts/qmi_nodes.py /usr/local/bin/
RUN chmod +x /usr/local/bin/*.sh /usr/local/bin/sms_ims.py
COPY entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh
ENTRYPOINT ["/entrypoint.sh"]
