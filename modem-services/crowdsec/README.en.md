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

- **Mail**. Set `mail.hostname` and `mail.enabled: true`. The parser check runs 144 synthetic events using `cscli explain`. To remove the parser, disable it using the same name and hostname before changing either.
- **Notifications**. Enable only with an existing private HTTP plugin file under `/etc/crowdsec/notifications/`. Match the YAML name and filename. Use POST, HTTPS on the configured host and a Bearer authorization header. Keep the token and topic private. The message body contains only type and duration. The lab uses a mock receiver.
- **Recovery**. `python3 -B crowdsec/manage.py list` shows local web IDs, addresses and time left. `python3 -B crowdsec/manage.py revoke-web ID IP` requires both fields and rejects network bans, external decisions, ranges and other scenarios. Allow for polling.
- **Rollback**. Changes are saved privately in `local/crowdsec-state/`. The manager validates before reloading CrowdSec and attempts automatic recovery on failure. `python3 -B crowdsec/manage.py rollback ID` checks for drift before restoring managed files. Keep the matching local YAML. This does not rotate credentials or replace Caddy and firewall configuration.
- **Upgrades**. Preserve `.env`, `local/`, private files, the CrowdSec database and Caddy volumes. Use the main Compose file without the legacy build override. Review the plan, run `docker compose build --pull caddy` and recreate affected services during maintenance. Retain volumes. Repeat `check` and `lab`. The lab requires the progressive policy and runs temporary loopback-only containers with disposable credentials and a separate firewall namespace.

[CrowdSec profiles](https://docs.crowdsec.net/docs/local_api/profiles/format/) · [Bouncer identities](https://docs.crowdsec.net/docs/local_api/bouncers/) · [Caddy module](https://github.com/hslatman/caddy-crowdsec-bouncer)

## Automatic recovery

Keep one Compose project and the private `local/crowdsec.yaml`. Copy the optional `supervision` section from the example when upgrading. Missing options at section level default to observation only. The self-healing timer runs under the engine operator's systemd user account with lingering enabled. The security services and UI must be running.

Review all protected hosts and paths first. From `modem-services` run the following commands.

```sh
python3 -B crowdsec/manage.py check
python3 -B crowdsec/manage.py pin-routes
python3 -B crowdsec/manage.py observe
sh services/self-healing/security/install.sh
systemctl --user status pdm-security.timer
```

The first pin trusts the reviewed deployment. The monitor stores a count and fingerprint of ordered selectors, groups and handlers from the local [Caddy API](https://caddyserver.com/docs/api/). Keep it on loopback. Review intentional route changes before pinning again. Drift stops repairs. Rerun the installer if the project moves.

Set the desired switches and rerun `plan`, `apply` and `check`. The timer runs roughly every two minutes. Create `local/crowdsec-state/maintenance` and wait for any active run to finish before maintenance. Remove the marker when done.

- `repair` requires repeated failures (`confirmations`, default 2), limits actions to one per cycle and waits at least `cooldown_minutes` (default 30) per component. A failed action is held until recovery. The monitor checks LAPI, policies, identities, polling, log progress against `access_log`, local TCP listening on `appsec_port` when required, IPv4/IPv6 chains and local sets. It can restart a validated engine, restart the firewall bouncer to reconcile local blocks or reload an unchanged Caddy configuration. It leaves stopped containers and community lists to their normal owners and never deletes decisions.
- `hub_updates` runs daily while healthy. Run `python3 -B crowdsec/manage.py update-hub` for a manual pass. Index refresh and a dry run precede [Hub upgrade](https://docs.crowdsec.net/docs/cscli/cscli_hub_upgrade/). Locally modified items are never forced. The rules are tested before reload and checked again afterwards. Recovery covers rule trees and supported existing data files, excluding the live database and credentials. The configuration volume retains `.pdm-hub-previous`. An interrupted snapshot at `.pdm-hub-next` prevents overwriting recovery data. Review the user service journal before retrying.
- `smart_notifications` replaces individual decision messages with fault, recovery and possible false-positive notices on the next eligible check, hourly aggregation and an optional `daily_digest` for the previous UTC day. Enable ntfy first. Pending counts survive delivery failures. Before disabling the timer revert smart notifications and apply the policy, then run `systemctl --user disable --now pdm-security.timer`.
- **Security** on the web and **Settings → Security** in Android 1.8 show sync times, local blocks, up to 20 expiry times, categories and seven UTC days of retained alerts. The report expires after six minutes. `GET /api/security/protection` is read-only and excludes addresses, hosts, paths and request bodies. Keep the panel private. Unblocking remains a local CLI action.
- Compatible successful events for Nextcloud previews, Mail, WebDAV, Immich, Home Assistant, NetBird, Vaultwarden and mail clients are hints for review only. They never grant an exemption and require sufficient metadata.

Manual and scheduled runs update one report. In **Security**, check the last success, consecutive attempts, stage, restore outcome and next eligible time. A running timer alone cannot confirm a successful refresh. Transient errors with untouched or verified restored state get two retries, 15 and 60 minutes after the respective failure. After those retries the daily interval resumes. Failed validation, an interruption or an uncertain rollback may suspend automatic updates. Inspect the configuration, snapshot and service health before a manual retry. A successful refresh clears the counter and hold. Respect the maintenance marker.

Run `python3 -B -m unittest discover -s tests`, `python3 -B crowdsec/manage.py lab` and inspect `journalctl --user -u pdm-security.service -n 20`. The lab uses synthetic events.

## Notification queue

The supervisor stores counts in `local/crowdsec-state/monitor.json`. After a failed ntfy delivery the delivery check stays negative until success, with retry delays doubling from two to sixty minutes. Restarting the timer preserves the queue. Logs contain only the HTTP code or error category and retry delay. The digest retains up to 14 UTC dates and aggregates older counts.

For HTTP 403, check the account and the final topic after routing. The [optional permission check](../ops/README.en.md#local-checks) uses the same private mapping for verification and explicit manual grants. Server acceptance does not prove delivery to a phone.
