FROM docker.io/library/docker:cli
RUN apk add --no-cache bash curl iptables util-linux coreutils gawk
COPY scripts/ /self-healing/scripts/
COPY config/settings.conf config/safety.conf config/checks.conf /self-healing/config/
COPY entrypoint.sh watchdog.sh /
RUN chmod 755 /entrypoint.sh /watchdog.sh /self-healing/scripts/*.sh
ENTRYPOINT ["/bin/bash","/entrypoint.sh"]
