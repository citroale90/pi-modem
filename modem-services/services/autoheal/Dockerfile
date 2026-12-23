# syntax=docker/dockerfile:1
FROM docker.io/willfarrell/autoheal:latest AS autoheal_release
FROM docker.io/library/alpine:3.24
RUN apk add --no-cache ca-certificates curl jq
COPY --from=autoheal_release /docker-entrypoint /docker-entrypoint
ENV AUTOHEAL_CONTAINER_LABEL="autoheal"
ENV AUTOHEAL_START_PERIOD="0"
ENV AUTOHEAL_INTERVAL="5"
ENV AUTOHEAL_DEFAULT_STOP_TIMEOUT="10"
ENV DOCKER_SOCK="/var/run/docker.sock"
ENV CURL_TIMEOUT="30"
HEALTHCHECK --interval=5s --timeout=5s CMD pgrep -f autoheal || exit 1
ENTRYPOINT ["/docker-entrypoint"]
CMD ["autoheal"]
LABEL org.opencontainers.image.version="1.2.0-pimodem.1"

# Alpine 3.24 requires the fixed Brotli 1.2.1 branch.
RUN v=$(apk info -v | sed -n 's/^brotli-libs-//p'); test -n "$v"; test "$(apk version -t "$v" 1.2.1-r0)" != "<"
