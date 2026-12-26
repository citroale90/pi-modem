FROM docker.io/library/docker:cli
RUN apk add --no-cache bash curl iptables util-linux coreutils gawk iproute2 iproute2-tc python3 iputils
COPY scripts/ /self-healing/scripts/
COPY config/settings.conf config/safety.conf config/checks.conf /self-healing/config/
COPY sqm.py sqm-guard.sh line_quality.py /opt/
COPY entrypoint.sh watchdog.sh /
RUN chmod 755 /entrypoint.sh /watchdog.sh /self-healing/scripts/*.sh
ENTRYPOINT ["/bin/bash","/entrypoint.sh"]
