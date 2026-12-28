FROM docker.io/library/caddy:2-builder AS builder
ENV GOMAXPROCS=2
RUN xcaddy build "$CADDY_VERSION" \
    --with github.com/caddy-dns/desec@latest \
    --with github.com/hslatman/caddy-crowdsec-bouncer@latest \
    --with github.com/mholt/caddy-ratelimit@latest \
    --with github.com/mholt/caddy-l4@latest
FROM docker.io/library/caddy:2-alpine
COPY --from=builder /usr/bin/caddy /usr/bin/caddy
RUN caddy list-modules | grep -Fxq http.handlers.crowdsec
