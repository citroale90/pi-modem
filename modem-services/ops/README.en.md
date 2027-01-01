# Reliability

[Italian setup guide](README.md) · [Desktop](../../docs/assets/reliability-en.png) · [Mobile](../../docs/assets/reliability-mobile-en.png)

Open Reliability in the management dashboard or in Android 1.9.2 settings. Screenshots use synthetic fixtures. The API accepts a GET request to `/api/reliability?days=1` with 1, 7 or 30 days.

- The 24 equal bars show observed connectivity in green, at least one WAN interruption in amber and no observations in grey.
- Availability is online time divided by observed time. Each positive observation covers up to 30 seconds or until the next sample. An isolated failed probe or a missing measurement stays unknown. Two consecutive failures confirm an outage. Mobile disconnects and loss of IPv4 still count when CAKE is waiting.
- Overlapping reports count once. IPv4 timestamps take precedence over mobile polling, then WAN probes. Mean time to recovery includes only verified outages that start and finish within the period. Availability uses the portion within the window. Check coverage alongside availability, especially when older events predate the samples.
- An IP change within 60 seconds of recovery is attached to the event. Standalone changes, Ethernet drops, updates and self-healing actions are separate from WAN downtime. Restart requests with no confirmed outcome remain unverified.
- The web view reads up to 256 entries from `timeline`. The `events` field keeps the latest 32 compatible entries for Android 1.9.2. SQLite samples expire after 30 days. Local history retains up to 50 intervals per mobile source and 256 Ethernet drops.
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

## Modem RPS and IRQ

Both settings default to `unmanaged`. On a four-core Pi with one QMI receive queue, check that `PDM_WWAN` and `PDM_CONTROL_PORT` point to the same USB interface. They default to `wwan0` and `cdc-wdm0`. Use simple unquoted assignments in `.env`.

1. In `modem-services` run `bash start_system.sh --check` to read the mask and effective CPU without writing to the host.
2. Set `WWAN_RPS_MODE=all` to distribute receive flows across all four cores. Optionally set `WWAN_USB_IRQ_CPU=2` to direct a dedicated xHCI controller’s interrupt to core 2.
3. On an idle line run `sudo bash start_system.sh` and repeat the check. Expect mask `f`. Check **Diagnostics** and `journalctl -u pi-modem-rx.service`.

The script installs a root-owned copy in `/usr/local/sbin/pi-modem-rx`. A udev rule starts the one-shot service at boot and when the radio reappears. It resolves the interrupt number each time, preserves custom masks and skips IRQ changes on shared or ambiguous controllers. Repeat step 3 after editing the settings or script. No privileged containers are needed.

To undo managed settings, apply `WWAN_USB_IRQ_CPU=default` while keeping `all`, then apply `WWAN_RPS_MODE=off`. Finally set both to `unmanaged` and rerun the installer to remove managed files. Removal alone leaves runtime values unchanged.

## Adaptive band selection

Open **Connection → Bands and 5G readings** to compare B7, B3 and B1+B3+B7, each with n78 NSA. These profiles specify allowed bands. The network decides which carriers to aggregate. The panel shows valid days, rates, loaded latency, scores and the reason for the last decision. A dash means more data is needed.

This option uses the existing `self-healing` cycle and volume. Start with a compatible SIMCom modem on one of the three recognised profiles, live data and management access, `SELF_HEALING=1`, `compose.sqm.yml` and working SQM. Check both probes, the local voice service, watchdog and DDNS (`PDM_DDNS_STATUS`, `PDM_DDNS_OWNERS`) first. Set `PDM_QMI` to a local device such as `/dev/cdc-wdm0` matching `PDM_CONTROL_PORT=cdc-wdm0` and the radio behind `PDM_WWAN`. The hotplug proxy alone is insufficient.

- Set `WWAN_BAND_POLICY=adaptive` in `.env`. Keep `SQM_DEGRADE=0` to observe the comparison. Changes require both `SQM_DEGRADE=1` and `PDM_HEAL_ACTIONS=true`. The latter also enables configured repairs. If you use the socket filter, regenerate and reload its rules after editing Compose settings. Apply the configuration to the affected services.
- Keep `SQM_TRIALS=off` for history without automatic runs. With `active`, the supervisor can measure the current profile when data is missing. With `pair`, it can also try an alternative temporarily and compare both on the same server. Tests require `PDM_ACTIONS=true` and a panel built with `PDM_SPEEDTEST=true`. Review the Ookla CLI licence and terms first. The standard limit is one automatic session per rolling 24 hours, with one or two tests and CAKE active. Each test stops when the supervisor detects 50 seconds or 350 MB of WAN traffic. The counters are sampled, so actual usage can exceed the threshold.
- Each profile needs two valid days in the same local hour over seven days. The score uses median daily P95 rates with at least 30 measurements per direction. Latency uses the mean of both loaded P95s. Partial imports are excluded. A complete automatic test can fill a missing day without double counting. Download carries 55 points, upload 30 and latency 15. Each rate is divided by its maximum across the comparison. The lowest delay is divided by each measured delay.
- A change requires **more than 15% relative improvement**. A history-based selection requires at least five minutes of observation with real traffic. If the gain falls short or cannot be confirmed within half an hour, the supervisor requests a rollback at the next safe opportunity. A paired test also rolls back if the second result is incomplete or comes from a different server. After a decision ends, the next selection waits at least an hour. At most two new selections can start in 24 hours. B3 to multiband goes through B7.

Changes require a stable, quiet link, n78, synchronised DDNS and recent telemetry. Calls, detected interactive sessions and running tests defer operations including rollback. With no history for the alternatives, `off` and `active` can stay on the current profile indefinitely. The supervisor never requests an IP renewal for tuning. A band change can still interrupt connectivity or change your IP. To disable selection, wait for any test to finish, restore your previous policy and set `SQM_TRIALS=off`. Disabling the feature does not force a band.

### Training week

With `SQM_TRIALS=pair`, set `SQM_LEARN_FROM` in `.env` to the first local date in `YYYY-MM-DD` format and apply the configuration to `self-healing`. Check the service time zone. A blank, invalid or expired date keeps the normal limit. Automatic tests are off in the public configuration.

For seven calendar days the supervisor can run up to two comparisons per rolling 24 hours, one between **09:00 and 10:00** and another between **21:00 and 22:00**, at least eight hours apart. Within each slot it prefers the alternative with fewer valid days and breaks ties by choosing the least recently tried one. The overall limit of two new selections per 24 hours includes changes suggested by history. Two pairs can consume about 1.4 GB per day.

The supervisor reserves the slot before the first measurement. An interrupted attempt still counts. The last 15 minutes are reserved for finishing the comparison. Busy slots are skipped without catch-up. If the second test cannot start in time after a switch, the supervisor requests a rollback as soon as it is safe. The same safeguards apply in both slots.

**Connection** shows the training day, the return date and the next possible start in modem local time. Day eight restores the limit of one pair per 24 hours since the last attempt. Restarts and updates preserve the dates. No extra timers are required.

### Local SSH during measurements

When an inventory service periodically connects over SSH, you can let a single automatic measurement already in progress finish. The decision uses the TCP source, regardless of account or key. SSH access rules are unchanged. The default protects every session.

With the SQM overlay, adapt the following fictional example in your private `.env`. Set the modem IPv4, one or more distinct private CIDRs separated by commas without spaces, and the actual SSH port. Exclude the router transit network and VPN ranges. If NAT hides the source, set the same three values on [Pi-Dock-Wifi](https://github.com/citroale90/pi-dock-wifi/blob/main/docs/en/NETWORK.md#ssh-to-pi-modem).

```dotenv
SQM_SSH_LAN_IP=10.80.0.1
SQM_SSH_LAN_CIDRS=10.21.0.0/24,10.22.0.0/24
SQM_SSH_PORT=22
```

On the modem, check that `ip route get 10.21.0.5` and `ip route get 10.22.0.5` both return via the router. If a route is missing, add it to your persistent network configuration before removing NAT. Never trust a shared router address as a local client range. Leave the feature disabled if a VPN or proxy can present the same address as an allowed client.

| Detected sessions | New tests and band changes | Running automatic measurement |
|---|---|---|
| Only recognized local SSH | Wait | Continues |
| VPN SSH, hidden source, other interactive session or active relay | Wait | Stops |
| Local SSH with simultaneous remote access, a call or missing readings | Wait | Stops |

To verify without a speed test, open a fresh direct SSH connection. Wait for **SSH locale** in the Italian dashboard under **Connessione**. Repeat over VPN and check that the label disappears. Existing connections can retain their old NAT mapping. To restore the original protection, clear both LAN fields and recreate `self-healing`, then disable the router exception. No SSH server settings change.

### Reading the comparison

In **Connection**, check the active profile, test mode and reason for waiting. By default, SSH and interactive sessions stay protected even when idle. Only on the configured loopback relay port, the supervisor observes byte counters in memory for 90 seconds to distinguish idle sockets and small periodic heartbeats from session traffic. Missing data, a new connection or other traffic puts selection on hold.

A second reading after 250 ms distinguishes a short outbound SSH connection that closed without observed data from a persistent session and checks split local relay heartbeats. Missing data or detected activity still blocks testing. **Last interrupted test** retains a reason, timestamp and profile without addresses or session text. Limits remain 50 seconds and 350 MB per test.

Speed test history shows the profile, cell, channels and signal when the radio context matches at both ends of a test. For older results the panel requires at least a minute of consistent observations on each side, with no detected call, outage or IP change in the window. Ambiguous results stay unassigned. The supervisor receives only the profile, time, rates and latency of up to 30 recent manual tests with CAKE active. A complete test can fill a missing day after real traffic and automatic tests. Each day counts once per profile and hourly slot.

In **Reliability**, with SQM and MIMO diagnostics enabled, the panel reads the four receivers over QMI during downloads from 10 Mbit/s, even with the page closed. It compares groups of ten samples for the same profile, LTE cell, 5G channel and speed range (below or at least 50 Mbit/s). A receiver is flagged if it trails the best one by at least 10 dB in eight or more complete readings out of ten. Layers appear only when measured by live diagnostics. A persistent gap warrants checking the antennas and cables.

Expand a disconnection in the event log to see the sequence of available observations. The Caddy route check covers local configuration. External reachability requires a separate check. The panel retains the new observations for 30 days in the existing reliability database.

## Selective rebuilds

From modem-services run `python3 -IB ops/update.py modem-ui` to validate an existing installation. Append `--engine podman` when Docker Compose is connected to Podman. Add `--apply` to rebuild one local image after checking for calls. Only modem-ui, self-healing and autoheal are supported. Changed configuration, unhealthy targets, missing devices or mounts, and published port mappings block the update. A failed health check triggers image rollback. Keep your local files and data backed up separately. Restoring an image cannot undo changes to bind-mounted sources or data migrations.

## Radio and latency

In the web dashboard open **Reliability → Radio and latency**. With SQM and telephony enabled, samples with a verified call state contribute to median and 95th percentile WAN latency. The p95 appears at 20 valid samples per group. The panel uses the fastest available probe reply. Samples with no reply still count towards WAN availability.

| Group | Condition |
| --- | --- |
| Idle | No call, download below 5 Mbps and upload below 1 Mbps |
| Under load | No call, at least 20 Mbps down or 5 Mbps up |
| Call | Confirmed call below both load thresholds |
| Call under load | Confirmed call with at least one load threshold reached |

Intermediate traffic outside calls and unknown call states are excluded from these groups. An additional SQLite table stores time, a boolean and RSRQ for 30 days. Older samples still count towards availability. For antenna comparisons, use fresh RSRQ and SINR averages for the same profile at a similar time of day and load. Move one antenna at a time. These measurements leave CAKE and band selection unchanged.

## Local checks

Run commands from `modem-services`. Set `PDM_REPORTS=./local/observe` in `.env` and recreate affected services if the mount changes. The dashboard accepts reports up to seven minutes old. The passive observer stays separate from the engine-enabled check.

```sh
umask 077
mkdir -p local/observe
cp -n ops/assurance.example.json local/assurance.json
```

On Linux check that the panel can read reports and the supervisor can write them. For rootful containers running as UID 0 without remapping and an operator-owned directory with mode 0700, use `setfacl -m u:0:rwx local/observe` if needed. With user namespaces use the mapped host UID. The dashboard mount stays read-only. Keep the parent `local/` and private mapping restricted.

Edit the private copy of the [example mapping](assurance.example.json). Omit unused sections. Set `scan` to read ClamAV status and `delivery` to check the [CrowdSec supervisor](../crowdsec/README.en.md) queue. For an external ntfy installation, specify `docker` or `podman`, the container name and the **final** topics after routing for each dedicated account. Keep passwords and tokens out of this file.

Run `python3 -IB ops/check_access.py` as the engine operator. It checks explicit write-only permissions, caches successful checks for 15 minutes and writes only status, timestamps and codes to `local/observe/assurance.json`. Review the mapping before correcting missing permissions. Only `python3 -IB ops/check_access.py --grant-missing` grants missing write-only access for existing accounts on exact topics. Admins, extra rules and wildcard topics require manual review. This command never revokes rights or sends messages.

If using the security timer, rerun `sh services/self-healing/security/install.sh` after updating the files. The optional check runs after supervision. Retire any duplicate overrides for this check. Alternatively schedule the read-only command every two minutes. To disable it, move the mapping away from `local/assurance.json` and stop any separate schedule.

After the first check, verify the enabled services.

```sh
docker compose exec -T modem-ui test -r /run/pdm-report/assurance.json
docker compose exec -T self-healing test -w /run/pdm-report
```

### Optional scan

[ClamAV and Ofelia](antivirus/compose.yaml) run in a separate project. Start with a test directory and a regular Linux user. Retain the three environment variables for subsequent commands. Initial signature updates require Internet access.

```sh
mkdir -p local/antivirus/results local/antivirus/schedule local/scan-example
printf '%s\n' 'ClamAV sample' > local/scan-example/sample.txt
export AV_SCAN_ROOT="$PWD/local/scan-example" AV_UID="$(id -u)" AV_GID="$(id -g)"
docker compose -f ops/antivirus/compose.yaml config -q
docker compose -f ops/antivirus/compose.yaml up -d --build
docker compose -f ops/antivirus/compose.yaml ps
touch local/antivirus/schedule/request
```

Wait for signatures and check `local/antivirus/results/status.json`. Health requires PONG and daily signatures less than seven days old. The first run may already have started during the catch-up window. Attempts are at least six hours apart. Ofelia runs without networking or an engine socket and requests a scan on Mondays at 03:00 UTC. After eight days without success, the next catch-up window runs from 01:00 to 06:00 UTC. Detections require manual review. Scans keep only counts, timestamps and outcomes, run for up to ten hours and use at most one CPU. They never delete detected files.

Select a readable directory without administrative sockets. Change `AV_SCAN_ROOT` and repeat `up -d`. Scans stay on the selected filesystem with a read-only bind. For the Linux root directory, review sensitive mounts first and add `-f ops/antivirus/host-root.yaml` after creating an empty `local/antivirus/empty-run` directory to mask `/run`. Root access exposes private files to the scanner. To pin Ofelia, set `AV_SCHEDULER_IMAGE` to a verified digest. Stop the project with the same files and `down`, retaining the signature volume.

## Socket filter

The [optional overlay](../compose.guard.yml) enables dashboard management and replaces engine binds with separate read-only directories. The host service retains engine privileges. Accessible logs and metadata may contain sensitive information. Restrict panel access. The filter cannot isolate services that already hold host privileges.

1. Use Linux, Compose, awk, Python 3.11+ and Go 1.22 or later. Enable persistent user services. Append `compose.guard.yml` to `COMPOSE_FILE` in `.env`, for example `COMPOSE_FILE=docker-compose.yml:compose.guard.yml`. Retain other required overlays. With a rootful engine set `PDM_GUARD_GID` to the numeric primary group of the operator, preferably a dedicated group. Check ID mappings with user namespaces. The private parent stays 0700, role directories 0710 and sockets 0660.
2. Generate the policy. For external Beszel, append `--beszel` and mount only `local/guard/beszel-agent` read-only, pointing its client to the mounted `engine.sock`. This optional role can read statistics, logs, processes and metadata across all containers.

```sh
umask 077
mkdir -p local/guard
chmod 700 local/guard
docker compose config -q
python3 -IB ops/guard/generate.py
(cd ops/guard && go test ./... && go build -trimpath -o ../../local/guard/broker .)
```

3. Review `policy.next`. The UI inherits visible services, explicitly enabled actions and fixed diagnostic commands. The supervisor can restart eligible services only with repairs enabled. Autoheal gets one restart per grant for an observed unhealthy ID labelled `pdm.autoheal=true`. Grants expire after two minutes. For first installation adjust paths and `PDM_ENGINE_SOCKET` in the [user unit](guard/pdm-guard.service). The template targets rootful Podman. For Docker select the appropriate Unix socket.

```sh
mv local/guard/policy.next local/guard/policy.json
mkdir -p ~/.config/systemd/user
install -m 600 ops/guard/pdm-guard.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now pdm-guard.service
systemctl --user status pdm-guard.service
curl -fsS --max-time 4 --unix-socket local/guard/modem-ui/engine.sock http://localhost/_ping
docker compose --dry-run up -d
```

4. Verify the `OK` response and dry run. During maintenance recreate only affected active clients with `docker compose up -d --no-deps` followed by their service names. Check health, filter logs and diagnostics. After changing names, permissions, modules or diagnostic programs, regenerate and compare the policy, retain the previous file and restart the filter after replacement. To revert, restore the previous policy or restore the saved Compose configuration, recreate only the consumers and stop the filter after disconnecting them. Review restored socket permissions.

## Diagnostics in 3.21

- **Latency.** The loaded row includes three mutually exclusive groups for download only, upload only and simultaneous traffic. Thresholds are 20 and 5 Mbps respectively. Calls remain separate. The dashboard counts samples above 100 ms and requires at least 20 measurements per group for p95.
- **CAKE.** With `SQM_DOWN_MODE=full`, `shadow_down` in `GET /api/sqm` estimates the regulator’s proposed cap. A null value means no cap is proposed. Download remains unrestricted. In `autorate`, the download regulator retains its reference peak during a transfer and reassesses capacity after 30 seconds at an unchanged cap under congestion. Compare useful throughput and latency at similar times, signal levels and loads. Keep the original profile unless the improvement is repeatable.
- **Memory.** The observer separates logical swap usage, actual zram memory, swap activity per interval, memory pressure and OOM kills. Scan peaks cover the observed samples since the scan started. Check data availability before changing limits. Set `PDM_SCAN_STATUS` in the observer unit to point to a custom scan report.
- **Services.** The dashboard combines concurrent list requests and shows the age of the last success when available. It avoids actions based on stale lists. The socket filter records status reads lasting at least one second by role and type, without parameters. If using a direct socket, check Autoheal group access after dropping capabilities. Prefer the filter.
- **Processes.** The antivirus supervisor reaps exited children. For the proxy see [Caddy and init](#caddy-and-init).
- **Logs.** If the journal and syslog contain the same Podman health checks, you can [filter the second copy](#podman-and-syslog).

## Caddy and init

The new `.env.example` sets `PDM_CADDY_INIT=true`. Caddy remains optional. When enabled, the runtime’s init process forwards signals and reaps exited orphans. Existing installations with the variable unset or empty keep the Compose fallback of `false`. Add the setting to your existing `.env` to opt in.

Check init support with the local image before recreating the proxy. From `modem-services`, use the engine running your installation (`podman` or `docker`).

```sh
podman run --rm --network none --pull=never --init --entrypoint /bin/sh \
  localhost/pi-modem-caddy:local -ec 'cat /proc/1/comm && caddy version'
```

If Podman reports a missing init helper, install `catatonit` through your distribution and repeat the check, or set `PDM_CADDY_INIT=false`. Use the Compose client connected to the same engine. Back up the current configuration and plan a short HTTPS interruption. With `CADDY=1` and the image already available, recreate only the proxy.

```sh
docker compose config --quiet
docker compose up -d --no-deps --no-build --pull never --force-recreate caddy
docker compose exec -T caddy cat /proc/1/comm
docker compose ps caddy
```

Podman may show `podman-init` as PID 1. Check for `healthy`, compare HTTPS responses from your usual services and, if configured, verify CrowdSec with `python3 -B crowdsec/manage.py observe`. To roll back, restore the previous setting and repeat the selective recreation.

## Podman and syslog

The [optional filter](35-pdm-podman.conf) matches Podman `container health_status` messages with a `healthy` result, zero consecutive failures and priority `notice`, `info` or `debug`. Failed checks, warnings, errors, starts and stops still pass through. The journal also retains the first success after a failure. The rule affects new writes and leaves existing files intact.

1. Check that the journal retains the events long enough and syslog receives a second copy. Inspect recent results with `journalctl -t podman PODMAN_EVENT=health_status --since '10 minutes ago'`.
2. Review rule ordering. For matching events, `stop` skips **all** later actions. Place the rule after security destinations and before the general syslog copy only if no subsequent destination needs those events.
3. From `modem-services`, run the private socket test. If the host limits rsyslog access to temporary files, use the isolated test in the [workflow](../../.github/workflows/ci.yml) and keep host protections enabled. Back up any existing configuration you plan to replace.

```sh
python3 -IB tests/check_rsyslog.py
sudo install -m 0644 ops/35-pdm-podman.conf /etc/rsyslog.d/35-pdm-podman.conf
sudo rsyslogd -N1 && sudo systemctl restart rsyslog.service
```

Check that the journal still receives successes, syslog no longer gets duplicates and other messages arrive normally. If validation fails or to roll back, move the new file outside the included paths, restore any previous copy and repeat validation before restarting rsyslog.

## Checking a backup

Set `PDM_EXPORT_MARKER` in the observer unit to a file containing the Unix timestamp of the last successful export. Optional `PDM_EXPORT_STATUS` points to a JSON receipt with `state` (`preparing`, `running`, `success`, `failed`), `started_at`, `completed_at` and optional `phase` and `phase_at`. Use timezone-aware ISO 8601 timestamps. The journal records durations between observed transitions. Without intermediate phases only the total is known. Short phases may fall between samples.

Use a completed, read-only snapshot on the backup host. From `modem-services`, with `EXPORT` pointing to the exported project root, run

The standard Compose setup uses the `dashboard` volume. The example assumes its contents were exported under `services/modem-ui/data/`. Adapt the relative paths in the command and service if the backup layout differs. Never target a live volume.

```sh
python3 -IB ops/restore_check.py "${EXPORT:?}" \
  services/modem-ui/data/reliability.sqlite3 services/modem-ui/data/modem-ui.sqlite3 \
  --require docker-compose.yml --report ./restore.json
```

This runs SQLite `integrity_check` on temporary copies, checks for tables and rejects non-standalone databases, files over 512 MiB or databases older than 192 hours. Adjust age with `--max-age-hours`. Repeat `--require` for essential files such as a backed-up socket policy. Full system recovery and PostgreSQL restores need separate tests.

For optional weekly checks install the script in `/usr/local/lib/pi-modem/`, both `restore-check.*` units in `/etc/systemd/system/` and set `EXPORT=/mnt/backup/modem-services` in `/etc/pi-modem-restore.conf`. Use a path readable by the dynamic user. Keep backups private and use a dedicated group in `SupplementaryGroups` if needed. Run `systemctl daemon-reload` and `systemctl start restore-check.service` before `systemctl enable --now restore-check.timer`. Transfer only the report at `/var/lib/pi-modem-restore/restore.json` through your existing secure channel to `local/observe/restore.json` on the modem with read access for the panel. Reports expire after 31 days. To pause, run `systemctl disable --now restore-check.timer`.

## Recover existing history

The dashboard reads the modem’s local records automatically. To import paired carrier loss and return messages from `kern.log*` and L2 restart requests from `logs/healing.log*`, run once on the host from `modem-services`. Replace `eth0` with the physical port towards the router. Use read access to the logs and the supervisor’s time zone. Back up any previous import before repeating. The file contains only timestamps, categories and outcomes from the past 30 days.

```bash
umask 077
mkdir -p local/observe
tmp=$(mktemp local/observe/events.XXXXXXXX)
python3 -IB ops/import_events.py --lan eth0 > "$tmp" &&
    mv "$tmp" local/observe/reliability-history.json
```
