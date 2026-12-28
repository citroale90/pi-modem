# CrowdSec for modem-services

[Italiano](README.md) · [Policy example](policy.example.yaml) · [Deployment guide](../../docs/en/GUIDE.md)

The main Compose file **builds Caddy with CrowdSec included** when Caddy is selected. The demo remains standalone. Only sites with the `crowdsec` handler enforce web decisions. AppSec remains a separate WAF integration.

## Enforcement

| Event | Action |
| --- | --- |
| Remediable single-IP `crowdsecurity/http-crawl-non_statics` | `throttle` on all sites with the handler, HTTP 429 with Retry-After |
| Repeated decisions for the same IP and scenario within 24 hours | 5 minutes, 30 minutes, 2 hours and then 24 hours |
| Other scenarios, authentication, CVEs and ranges | Native profiles retain their durations. The firewall enforces only `ban` |
| Optional Nextcloud Mail avatar support | Classify exact GETs on the configured host with an encoded address, no query and status 200, 204, 304 or 499 as images |

An IP may represent multiple clients. There is no carrier, cookie or user-agent exemption. A network ban still affects services outside the HTTP filter. Revocation keeps the repeat history.

## Setup

Run from `modem-services` on Linux with Python 3.11+, PyYAML, Compose and the engine CLI. Engine access grants administrative privileges. Keep local recovery access. Check iptables, ipset and the existing chains before enabling the host firewall.

1. Start with `.env.example` if `.env` is absent. Set `CADDY=1`, `CROWDSEC=1` and leave `FIREWALL` blank until registration. The lab also uses the dashboard image. Match the names in YAML to your containers. Select `engine: podman` if using the native Podman CLI.

```sh
umask 077
mkdir -p local
test -e local/crowdsec.yaml || cp crowdsec/policy.example.yaml local/crowdsec.yaml
docker compose build caddy
docker compose up -d caddy crowdsec
docker compose exec -T crowdsec cscli lapi status
docker compose exec -T caddy caddy list-modules | grep -Fx http.handlers.crowdsec
python3 -B crowdsec/manage.py register
```

2. Wait for LAPI readiness before registering. The manager stores the dedicated web key in Caddy's private volume. For a new firewall identity, run `docker compose exec -T crowdsec cscli bouncers add pdm-firewall -o raw` privately. Put the result in `PDM_BOUNCER_KEY` in the mode 600 `.env` file only. Keep an existing registration and match the name in YAML when upgrading. Never share keys across components or publish rendered Compose output.
3. For private HTTPS adapt [Caddyfile.example](Caddyfile.example) in `local/Caddyfile`. Configure [TLS files](../../android/README.md), `PDM_HOST`, `PDM_TLS_BIND`, `PDM_TLS_DIR` and `PDM_CADDYFILE=./local/Caddyfile`. Keep the dashboard on a trusted network and require authentication before external exposure. On existing sites merge the global block and handler while preserving TLS, authentication, AppSec and routing. Keep VPN control endpoints outside the web filter for continuity during a 429. Review individual site coverage in addition to the handler count.
4. Set `FIREWALL=1`. The [firewall template](firewall.yaml) is mounted read-only. For a custom file set `PDM_FIREWALL_CONFIG`. Keep only `ban` and at least INPUT and FORWARD. Review DOCKER-USER where applicable. Review the dry run and allow two polling intervals before checking.

```sh
docker compose config -q
docker compose --dry-run up -d
docker compose up -d caddy crowdsec crowdsec-firewall-bouncer
python3 -B crowdsec/manage.py plan
python3 -B crowdsec/manage.py lab
python3 -B crowdsec/manage.py apply
python3 -B crowdsec/manage.py check
```

## Maintenance

Edit `local/crowdsec.yaml` and repeat plan, apply and check. Unsupported profiles and unmanaged notification lists require review. Set `web.scenarios: []` to return crawl events to native profiles. Durations use integer seconds, minutes or hours with suffix s, m or h. Keep polling intervals below the 35-second freshness check.

- **Mail**. Set `mail.hostname` and `mail.enabled: true`. The parser check runs 128 synthetic events using `cscli explain`. To remove the parser, disable it using the same name and hostname before changing either.
- **Notifications**. Enable only with an existing private HTTP plugin file under `/etc/crowdsec/notifications/`. Match the YAML name and filename. Use POST, HTTPS on the configured host and a Bearer authorization header. Keep the token and topic private. The message body contains only type and duration. The lab uses a mock receiver.
- **Recovery**. `python3 -B crowdsec/manage.py list` shows local web IDs, addresses and time left. `python3 -B crowdsec/manage.py revoke-web ID IP` requires both fields and rejects network bans, external decisions, ranges and other scenarios. Allow for polling.
- **Rollback**. Changes are saved privately in `local/crowdsec-state/`. The manager validates before reloading CrowdSec and attempts automatic recovery on failure. `python3 -B crowdsec/manage.py rollback ID` checks for drift before restoring managed files. Keep the matching local YAML. This does not rotate credentials or replace Caddy and firewall configuration.
- **Upgrades**. Preserve `.env`, `local/`, private files, the CrowdSec database and Caddy volumes. Use the main Compose file without the legacy build override. Review the plan, run `docker compose build --pull caddy` and recreate affected services during maintenance. Retain volumes. Repeat `check` and `lab`. The lab requires the progressive policy and runs temporary loopback-only containers with disposable credentials and a separate firewall namespace.

[CrowdSec profiles](https://docs.crowdsec.net/docs/local_api/profiles/format/) · [Bouncer identities](https://docs.crowdsec.net/docs/local_api/bouncers/) · [Caddy module](https://github.com/hslatman/caddy-crowdsec-bouncer)
