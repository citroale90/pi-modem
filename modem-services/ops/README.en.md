# Reliability

[Italian setup guide](README.md) · [Desktop](../../docs/assets/reliability.png) · [Mobile](../../docs/assets/reliability-mobile.png)

Open Reliability in the management dashboard or in Android 1.9.2 settings. Screenshots use synthetic fixtures. The API accepts a GET request to `/api/reliability?days=1` with 1, 7 or 30 days.

- Each of the 24 bars represents an equal part of the window. Green means every valid sample received at least one reply. Amber means both probes failed in at least one sample. Grey indicates missing measurements.
- Availability is the fraction of valid samples with replies. Coverage estimates how much of the period was observed at a nominal 30-second interval. Two consecutive failures confirm an outage. Mean recovery time includes only completed incidents without missing observations. Samples expire after 30 days. The timeline shows up to 32 recent events.
- The collector reads boot current, CPU frequencies, temperature, firmware flags and optional local power samples. A coincident traffic peak alone cannot establish electrical causation. Radio averages use download traffic above or equal to 10 Mbps. Profiles describe permitted bands. MIMO values are collected only while the existing diagnostic reader is active.

## Optional sources

Enable the existing SQM overlay for WAN observations. Set `PDM_REPORTS=./local/observe` before creating the services to include host readings and the update ledger. Create the directory and install [observe.service](observe.service) as a user service named pi-modem-observe.service. Adjust the project path if needed and check user service startup at boot. The panel has read-only access to the report directory. SSH identities stay outside that directory.

On an existing Duo witness, install duo_status.py under `/usr/local/lib/pi-modem/` and both duo-export units in the system unit directory. Enable the timer. Configure the modem’s `local/duo/config` with an SSH alias called witness, a dedicated private key, IdentitiesOnly, strict host checking and a pinned host key. On the witness, use the public key only with this forced command prefix.

```text
restrict,command="/usr/bin/cat /run/pi-modem-duo.json"
```

Check that requesting any command returns only status and timing fields. Missing or stale confirmations remain unknown. No relay controls or external alerts are implemented here.

For host networking, `PDM_TERMIX_PORT` checks local HTTP and `PDM_RUSTDESK=1` checks the TCP ports and UDP listener. Three consecutive failures confirm a fault. These probes are advisory. Each service should have a single recovery owner. The panel and recovery container opt into Autoheal independently using `PDM_AUTOHEAL` and `PDM_RECOVERY_AUTOHEAL`. Restart attempts reserve the cooldown before invoking the engine.

Put a hostname and expected IPv4 address separated by a space in `local/panel-dns` for the local DNS check. Only on the bundled dedicated DHCP LAN, setting `PDM_PANEL_FQDN` enables DNS on the LAN interface and advertises the gateway as resolver. Check port 53, upstream resolvers and firewall configuration first. Configure the host resolver separately.

Hourly history keeps exact peaks and counts with approximate P50, P95 and P99. The learner excludes partial imports and compares the same local hour on at least two days per profile with 30 usable measurements each. Improvement requires 15% higher speed with no additional delay, or at least 25% and 15 ms lower delay with at most 3% speed loss. Leave `SQM_DEGRADE=0` for advice only. Automatic degradation recovery also requires the existing call, interactive session, stability, connectivity, DDNS and profile checks.

## Selective rebuilds

From modem-services run `python3 -IB ops/update.py modem-ui` to validate an existing installation. Append `--engine podman` when Docker Compose is connected to Podman. Add `--apply` to rebuild one local image after checking for calls. Only modem-ui, self-healing and autoheal are supported. Changed configuration, unhealthy targets, missing devices or mounts, and published port mappings block the update. A failed health check triggers image rollback. Keep your local files and data backed up separately. Restoring an image cannot undo changes to bind-mounted sources or data migrations.
